from __future__ import annotations

from dataclasses import dataclass
from statistics import mean

from .http_client import detail_links, links, workbook

GAS_TARIFFS_PAGE = (
    "https://www.arera.it/area-operatori/prezzi-e-tariffe/"
    "tariffe-di-distribuzione-misura-oneri-generali"
)
REFERENCE_CONSUMPTION_SMC = 1400.0


@dataclass(frozen=True)
class GasValues:
    transport_fixed_annual: float
    transport_energy_per_smc: float
    charges_per_smc: float
    transport_source: str
    charges_source: str


def _gas_transport_from_workbook(url: str) -> tuple[float, float] | None:
    book = workbook(url)
    sheet = next(
        (
            item
            for item in book.worksheets
            if any(
                "zonatariffaria" in str(cell.value).lower()
                for row in item.iter_rows(min_row=1, max_row=min(item.max_row, 8))
                for cell in row
                if cell.value is not None
            )
        ),
        None,
    )
    if sheet is None:
        return None

    zones: list[tuple[float, float]] = []
    current_fixed = 0.0
    tier_rows: list[tuple[float, float, float]] = []

    def flush_zone() -> None:
        nonlocal tier_rows
        if not tier_rows:
            return
        variable = 0.0
        for start, end, rate_cents in tier_rows:
            lower = max(0.0, start - 1)
            upper = min(REFERENCE_CONSUMPTION_SMC, end)
            amount = max(0.0, upper - lower)
            variable += amount * rate_cents / 100
        zones.append((current_fixed, variable / REFERENCE_CONSUMPTION_SMC))
        tier_rows = []

    for row in sheet.iter_rows(values_only=True):
        zone = row[0] if len(row) > 0 else None
        if isinstance(zone, str) and zone.upper().startswith("AMBITO"):
            flush_zone()
            if "SARDEGNA" in zone.upper():
                current_fixed = -1.0
            else:
                # Cliente domestico G4-G6: cot + distribuzione + misura + ST + VR.
                current_fixed = sum(
                    float(row[index] or 0) for index in (1, 2, 5, 11, 12)
                )
        if current_fixed >= 0 and len(row) > 10:
            start, end, rate = row[8], row[9], row[10]
            if isinstance(start, (int, float)) and isinstance(rate, (int, float)):
                tier_rows.append(
                    (
                        float(start),
                        float(end or REFERENCE_CONSUMPTION_SMC),
                        float(rate),
                    )
                )
    flush_zone()

    if len(zones) < 5:
        raise ValueError("Ambiti tariffari gas insufficienti")
    return mean(item[0] for item in zones), mean(item[1] for item in zones)


def _gas_charges_from_workbook(url: str) -> float | None:
    book = workbook(url)
    for sheet in book.worksheets:
        rows = list(sheet.iter_rows(values_only=True))
        label = " ".join(
            str(value)
            for row in rows[:8]
            for value in row
            if value is not None
        ).lower()
        if "componenti tariffarie gs, rs e ug1" not in label:
            continue
        for row in rows:
            text = " ".join(str(value) for value in row if value is not None)
            if "1-6" in text and len(row) >= 6:
                # Centesimi €/Smc: GS + RS + UG1.
                return sum(float(row[index] or 0) for index in (3, 4, 5)) / 100
    return None


def fetch_gas_values() -> GasValues:
    transport: tuple[float, float, str] | None = None
    charges: tuple[float, str] | None = None
    errors: list[str] = []

    for detail in detail_links(GAS_TARIFFS_PAGE)[:24]:
        for attachment in links(detail, suffixes=(".xlsx", ".xls")):
            if transport is None:
                try:
                    parsed_transport = _gas_transport_from_workbook(attachment)
                    if parsed_transport:
                        transport = (*parsed_transport, attachment)
                except Exception as error:
                    errors.append(f"{attachment}: {error}")
            if charges is None:
                try:
                    parsed_charges = _gas_charges_from_workbook(attachment)
                    if parsed_charges is not None:
                        charges = (parsed_charges, attachment)
                except Exception as error:
                    errors.append(f"{attachment}: {error}")
        if transport and charges:
            break

    if transport is None or charges is None:
        raise RuntimeError(
            "Tariffe gas correnti non trovate. " + " | ".join(errors[-3:])
        )
    return GasValues(
        transport_fixed_annual=transport[0],
        transport_energy_per_smc=transport[1],
        charges_per_smc=charges[0],
        transport_source=transport[2],
        charges_source=charges[1],
    )
