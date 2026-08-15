from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from energy_data.electricity import fetch_electricity_values
from energy_data.gas import REFERENCE_CONSUMPTION_SMC, fetch_gas_values
from energy_data.market import fetch_market_values
from energy_data.taxes import fetch_tax_values
from energy_data.validation import validate_dataset


def build_dataset() -> dict:
    market = fetch_market_values()
    electricity = fetch_electricity_values()
    gas = fetch_gas_values()
    taxes = fetch_tax_values()
    now = datetime.now(timezone.utc)

    data = {
        "pun": round(market.pun, 6),
        "psv": round(market.psv, 6),
        "last_updated": now.isoformat(timespec="seconds"),
        "market_period": market.period,
        "period": f"{now.year}-Q{((now.month - 1) // 3) + 1}",
        "luce": {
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
            "acciseFreeKwhPerMonth": taxes.electricity_free_kwh_per_month,
            "accisePerKwh": taxes.electricity_excise_per_kwh,
        },
        "gas": {
            "traspFixedAnnual": round(gas.transport_fixed_annual, 6),
            "traspEnergyPerSmc": round(gas.transport_energy_per_smc, 6),
            "oneriPerSmc": round(gas.charges_per_smc, 6),
            "ivaLowTierAnnualSmc": 480.0,
            "acciseTiers": taxes.gas_excise_tiers,
        },
        "ivaDomestic": taxes.domestic_vat,
        "ivaBusiness": taxes.business_vat,
        "method": {
            "gasTransport": (
                "media nazionale degli ambiti ARERA, esclusa Sardegna; "
                f"quota energia equivalente a {REFERENCE_CONSUMPTION_SMC:g} Smc/anno"
            )
        },
        "sources": {
            "market": market.source,
            "electricityTransport": electricity.transport_source,
            "electricityAdjustments": electricity.adjustments_source,
            "electricityCharges": electricity.charges_source,
            "gasTransport": gas.transport_source,
            "gasCharges": gas.charges_source,
            "taxes": taxes.source,
        },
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

    try:
        data = build_dataset()
    except Exception as error:
        print(f"ERRORE: dataset non aggiornato: {error}", file=sys.stderr)
        return 1

    serialized = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if args.check:
        print(serialized)
        return 0

    if args.output.exists():
        previous = json.loads(args.output.read_text(encoding="utf-8"))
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
