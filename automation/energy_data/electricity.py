from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .http_client import (
    detail_links,
    links,
    parse_it_number,
    soup,
    workbook,
)

TRANSPORT_PAGE = (
    "https://www.arera.it/area-operatori/prezzi-e-tariffe/"
    "tariffe-trasmissione-distribuzione-e-misura-clienti-domestici"
)
CHARGES_PAGE = (
    "https://www.arera.it/area-operatori/prezzi-e-tariffe/"
    "oneri-generali-di-sistema-e-ulteriori-componenti"
)
CURRENT_ADJUSTMENTS_FALLBACK = (
    "https://www.arera.it/fileadmin/allegati/docs/25/"
    "588-2025-R-com-TABELLE.xlsx"
)


@dataclass(frozen=True)
class ElectricityValues:
    transport_fixed_annual: float
    transport_power_annual_per_kw: float
    transport_energy_per_kwh: float
    charges_fixed_non_resident_annual: float
    charges_per_kwh: float
    transport_source: str
    adjustments_source: str
    charges_source: str


def _transport_from_html() -> tuple[float, float, float]:
    page = soup(TRANSPORT_PAGE)
    candidates: list[tuple[int, list[str]]] = []
    for row in page.select("tr"):
        cells = [cell.get_text(" ", strip=True) for cell in row.select("th,td")]
        if cells and cells[0].isdigit() and len(cells) >= 5:
            candidates.append((int(cells[0]), cells))
    if not candidates:
        raise RuntimeError("Tabella trasporto elettrico non trovata")

    eligible = [entry for entry in candidates if entry[0] <= date.today().year]
    _, cells = max(eligible or candidates, key=lambda entry: entry[0])
    # Valori ARERA in centesimi: s1 fisso, s2 potenza, s3 energia.
    return (
        parse_it_number(cells[1]) / 100,
        parse_it_number(cells[3]) / 100,
        parse_it_number(cells[4]) / 100,
    )


def _sheet_label(sheet) -> str:
    return " ".join(
        str(cell.value)
        for row in sheet.iter_rows(min_row=1, max_row=min(sheet.max_row, 6))
        for cell in row
        if cell.value is not None
    ).lower()


def _find_customer_row(sheet, label: str):
    needle = label.lower()
    for row in sheet.iter_rows(values_only=True):
        text = " ".join(str(value) for value in row if value is not None).lower()
        if needle in text:
            return row
    raise ValueError(f"Riga '{label}' non trovata nel foglio {sheet.title}")


def _charges_from_workbook(url: str) -> tuple[float, float] | None:
    book = workbook(url)
    asos = None
    arim = None
    for sheet in book.worksheets:
        label = _sheet_label(sheet)
        if "elementi di asos" in label:
            asos = sheet
        elif "elementi di arim" in label:
            arim = sheet
    if asos is None or arim is None:
        return None

    resident_asos = _find_customer_row(asos, "di cui: residenti")
    non_resident_asos = _find_customer_row(asos, "di cui: non residenti")
    resident_arim = _find_customer_row(arim, "di cui: residenti")

    # Tabelle A/B: quota fissa in colonna C, quota energia in colonna E.
    fixed_cents = float(non_resident_asos[2] or 0)
    energy_cents = float(resident_asos[4] or 0) + float(resident_arim[4] or 0)
    return fixed_cents / 100, energy_cents / 100


def _adjustments_from_workbook(url: str) -> tuple[float, float] | None:
    book = workbook(url)
    for sheet in book.worksheets:
        label = _sheet_label(sheet)
        if "componenti tariffarie uc3 e uc6" not in label:
            continue
        resident = _find_customer_row(
            sheet, "utenza domestica in bassa tensione"
        )
        # Tabella UC: UC3 energia (C), UC6 potenza (E), UC6 energia (F).
        power_cents = float(resident[4] or 0)
        energy_cents = float(resident[2] or 0) + float(resident[5] or 0)
        return power_cents / 100, energy_cents / 100
    return None


def _latest_charges() -> tuple[float, float, str]:
    errors: list[str] = []
    for detail in detail_links(CHARGES_PAGE)[:32]:
        for attachment in links(detail, suffixes=(".xlsx", ".xls")):
            try:
                parsed = _charges_from_workbook(attachment)
                if parsed is not None:
                    return parsed[0], parsed[1], attachment
            except Exception as error:  # una tabella non pertinente non blocca la ricerca
                errors.append(f"{attachment}: {error}")
    raise RuntimeError(
        "Tabelle ASOS/ARIM correnti non trovate. " + " | ".join(errors[-3:])
    )


def _latest_adjustments() -> tuple[float, float, str]:
    errors: list[str] = []
    for detail in detail_links(CHARGES_PAGE)[:32]:
        for attachment in links(detail, suffixes=(".xlsx", ".xls")):
            try:
                parsed = _adjustments_from_workbook(attachment)
                if parsed is not None:
                    return parsed[0], parsed[1], attachment
            except Exception as error:
                errors.append(f"{attachment}: {error}")
    parsed = _adjustments_from_workbook(CURRENT_ADJUSTMENTS_FALLBACK)
    if parsed is not None:
        return parsed[0], parsed[1], CURRENT_ADJUSTMENTS_FALLBACK
    raise RuntimeError(
        "Tabelle UC3/UC6 correnti non trovate. " + " | ".join(errors[-3:])
    )


def fetch_electricity_values() -> ElectricityValues:
    fixed, power, energy = _transport_from_html()
    adjustment_power, adjustment_energy, adjustments_source = (
        _latest_adjustments()
    )
    charges_fixed, charges_energy, charges_source = _latest_charges()
    return ElectricityValues(
        transport_fixed_annual=fixed,
        transport_power_annual_per_kw=power + adjustment_power,
        transport_energy_per_kwh=energy + adjustment_energy,
        charges_fixed_non_resident_annual=charges_fixed,
        charges_per_kwh=charges_energy,
        transport_source=TRANSPORT_PAGE,
        adjustments_source=adjustments_source,
        charges_source=charges_source,
    )
