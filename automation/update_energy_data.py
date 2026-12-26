from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from energy_data.electricity import fetch_electricity_values
from energy_data.electricity_business import fetch_business_values
from energy_data.gas import REFERENCE_CONSUMPTION_SMC, fetch_gas_values
from energy_data.market import fetch_market_values
from energy_data.taxes import fetch_tax_values
from energy_data.validation import validate_dataset


def _attempt(name: str, build, previous: dict | None) -> tuple[dict, bool]:
    """Una fonte non raggiungibile non deve fermare le altre: resta il dato di prima."""
    try:
        return build(), True
    except Exception as error:
        if previous is None:
            raise
        print(f"AVVISO: {name} non aggiornato: {error}", file=sys.stderr)
        return previous, False


def _electricity() -> dict:
    electricity = fetch_electricity_values()
    return {
        "values": {
            "perditeRete": 0.10,
            "traspFixedAnnual": round(electricity.transport_fixed_annual, 6),
            "traspPowerAnnualPerKw": round(
                electricity.transport_power_annual_per_kw, 6
            ),
            "traspEnergyPerKwh": round(electricity.transport_energy_per_kwh, 6),
            "oneriFixedAnnualNonResidente": round(
                electricity.charges_fixed_non_resident_annual, 6
            ),
            "oneriPerKwh": round(electricity.charges_per_kwh, 6),
        },
        "sources": {
            "electricityTransport": electricity.transport_source,
            "electricityAdjustments": electricity.adjustments_source,
            "electricityCharges": electricity.charges_source,
        },
    }


def _business() -> dict:
    business = fetch_business_values()
    return {
        "values": {"tiers": business.tiers},
        "sources": {"electricityBusiness": business.sources},
    }


def _gas() -> dict:
    gas = fetch_gas_values()
    return {
        "values": {
            "traspFixedAnnual": round(gas.transport_fixed_annual, 6),
            "traspEnergyPerSmc": round(gas.transport_energy_per_smc, 6),
            "oneriPerSmc": round(gas.charges_per_smc, 6),
            "ivaLowTierAnnualSmc": 480.0,
        },
        "sources": {
            "gasTransport": gas.transport_source,
            "gasCharges": gas.charges_source,
        },
    }


def _taxes() -> dict:
    taxes = fetch_tax_values()
    return {
        "values": {
            "luce": {
                "acciseFreeKwhPerMonth": taxes.electricity_free_kwh_per_month,
                "accisePerKwh": taxes.electricity_excise_per_kwh,
            },
            "luceBusiness": {
                "accisePerKwh": taxes.electricity_excise_business_per_kwh,
            },
            "gas": {"acciseTiers": taxes.gas_excise_tiers},
            "ivaDomestic": taxes.domestic_vat,
            "ivaBusiness": taxes.business_vat,
        },
        "sources": {"taxes": taxes.source},
    }


def _from_previous(previous: dict, section: str) -> dict | None:
    if section not in previous:
        return None
    return {"values": previous[section], "sources": {}}


def build_dataset(previous: dict | None = None) -> dict:
    previous = previous or {}
    # Il mercato è il motivo dell'aggiornamento: se manca, si segnala l'errore.
    with ThreadPoolExecutor(max_workers=3) as pool:
        market_job = pool.submit(fetch_market_values)
        jobs = {
            name: pool.submit(
                _attempt, name, build, _from_previous(previous, name)
            )
            for name, build in (
                ("luce", _electricity),
                ("luceBusiness", _business),
                ("gas", _gas),
            )
        }
        taxes_previous = (
            {
                "values": {
                    key: previous[key]
                    for key in (
                        "luce",
                        "luceBusiness",
                        "gas",
                        "ivaDomestic",
                        "ivaBusiness",
                    )
                },
                "sources": {},
            }
            if "luceBusiness" in previous
            else None
        )
        taxes_job = pool.submit(_attempt, "taxes", _taxes, taxes_previous)
        market = market_job.result()
        parts = {name: job.result()[0] for name, job in jobs.items()}
        taxes, taxes_fresh = taxes_job.result()

    def with_taxes(section: str) -> dict:
        values = dict(parts[section]["values"])
        extra = taxes["values"][section]
        if taxes_fresh:
            values.update(extra)
        else:
            values.update({k: v for k, v in extra.items() if "accise" in k})
        return values

    now = datetime.now(timezone.utc)
    sources = dict(previous.get("sources", {}))
    sources["market"] = market.source
    for part in (*parts.values(), taxes):
        sources.update(part["sources"])

    data = {
        "pun": round(market.pun, 6),
        "psv": round(market.psv, 6),
        "last_updated": now.isoformat(timespec="seconds"),
        "market_period": market.period,
        "history": market.history,
        "period": f"{now.year}-Q{((now.month - 1) // 3) + 1}",
        "luce": with_taxes("luce"),
        "luceBusiness": with_taxes("luceBusiness"),
        "gas": with_taxes("gas"),
        "ivaDomestic": taxes["values"]["ivaDomestic"],
        "ivaBusiness": taxes["values"]["ivaBusiness"],
        "method": {
            "gasTransport": (
                "media nazionale degli ambiti ARERA, esclusa Sardegna; "
                f"quota energia equivalente a {REFERENCE_CONSUMPTION_SMC:g} Smc/anno"
            )
        },
        "sources": sources,
    }
    validate_dataset(data)
    return data


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/indices.json"),
    )
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    previous = (
        json.loads(args.output.read_text(encoding="utf-8"))
        if args.output.exists()
        else None
    )
    try:
        data = build_dataset(previous)
    except Exception as error:
        print(f"ERRORE: dataset non aggiornato: {error}", file=sys.stderr)
        return 1

    serialized = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if args.check:
        print(serialized)
        return 0

    if previous is not None:
        comparable_previous = {k: v for k, v in previous.items() if k != "last_updated"}
        comparable_new = {k: v for k, v in data.items() if k != "last_updated"}
        if comparable_previous == comparable_new:
            print(f"Nessuna variazione nei dati ufficiali: {args.output} invariato")
            return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(serialized, encoding="utf-8")
    print(
        f"Dataset valido scritto in {args.output}: "
        f"PUN={data['pun']} PSV={data['psv']} periodo={data['market_period']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
