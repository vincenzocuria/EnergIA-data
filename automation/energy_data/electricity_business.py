"""Rete, oneri e accise per usi diversi dall'abitazione in bassa tensione."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .electricity import CHARGES_PAGE, CURRENT_ADJUSTMENTS_FALLBACK, _sheet_label
from .http_client import detail_links, links, workbook

DISTRIBUTION_FALLBACK = (
    "https://www.arera.it/fileadmin/allegati/docs/25/"
    "575-2025-R-eel-TABELLE_TIT.xlsx"
)
METERING_FALLBACK = (
    "https://www.arera.it/fileadmin/allegati/docs/25/"
    "575-2025-R-eel-TABELLE_TIME.xlsx"
)
TRANSMISSION_FALLBACK = (
    "https://www.arera.it/fileadmin/allegati/docs/25/"
    "573-2025-R-eel-TABELLE.xlsx"
)

# Fasce di potenza BTA1-BTA6: etichetta ARERA e limite in kW.
BANDS = (
    ("inferiori o uguali a 1.5 kw", 1.5),
    ("superiori a 1.5 kw", 3.0),
    ("superiori a 3 kw", 6.0),
    ("superiori a 6 kw", 10.0),
    ("superiori a 10 kw", 16.5),
    ("disponibile superiore a 16,5 kw", 999999.0),
)


@dataclass(frozen=True)
class BusinessValues:
    tiers: list[dict[str, float]]
    sources: list[str]


def _row_text(row) -> str:
    return " ".join(
        value.strip() for value in row if isinstance(value, str)
    ).lower()


def low_voltage_band_rows(rows) -> list:
    """Le sei righe BTA, nell'ordine di BANDS."""
    found = []
    for needle, _ in BANDS:
        match = next(
            (
                row
                for row in rows
                if needle in _row_text(row)
                and "media tensione" not in _row_text(row)
                and (
                    "potenze impegnate" in _row_text(row)
                    or "altre utenze in bassa" in _row_text(row)
                )
            ),
            None,
        )
        if match is None:
            raise ValueError(f"Fascia '{needle}' non trovata")
        found.append(match)
    return found


def _year_columns(rows, year: int) -> list[int]:
    """Colonne dell'anno richiesto; a gennaio, se mancano, quelle dell'anno prima."""
    for candidate in (year, year - 1):
        columns = _columns_for(rows, candidate)
        if columns and any(
            isinstance(row[index], (int, float)) and row[index]
            for row in rows
            for index in columns
            if index < len(row) and row[index] != candidate
        ):
            return columns
    raise ValueError(f"Colonne dell'anno {year} non trovate")


def _columns_for(rows, year: int) -> list[int]:
    for row in rows:
        columns = [
            index
            for index, value in enumerate(row)
            if isinstance(value, str) and value.strip().lower() == f"anno {year}"
        ]
        if columns:
            return columns
        numeric = [index for index, value in enumerate(row) if value == year]
        if numeric:
            return numeric
    return []


def _sheet(url: str, label: str):
    for sheet in workbook(url).worksheets:
        if label in _sheet_label(sheet):
            return list(sheet.iter_rows(values_only=True))
    raise ValueError(f"Tabella '{label}' non trovata in {url}")


def _low_voltage_row(rows):
    for row in rows:
        text = _row_text(row)
        if "altre utenze in bassa tensione" in text:
            return row
    raise ValueError("Riga 'Altre utenze in bassa tensione' non trovata")


def _latest_charge_rows() -> tuple[list, list, str]:
    for detail in detail_links(CHARGES_PAGE)[:32]:
        for attachment in links(detail, suffixes=(".xlsx",)):
            try:
                book = workbook(attachment)
            except Exception:
                continue
            asos = arim = None
            for sheet in book.worksheets:
                label = _sheet_label(sheet)
                if "elementi di asos" in label:
                    asos = list(sheet.iter_rows(values_only=True))
                elif "elementi di arim" in label:
                    arim = list(sheet.iter_rows(values_only=True))
            if asos and arim:
                return asos, arim, attachment
    raise RuntimeError("Tabelle ASOS/ARIM per usi non domestici non trovate")


def fetch_business_values(today: date | None = None) -> BusinessValues:
    year = (today or date.today()).year

    distribution = _sheet(DISTRIBUTION_FALLBACK, "per i clienti non domestici")
    fixed_col, power_col, energy_col = _year_columns(distribution, year)[:3]
    distribution_rows = low_voltage_band_rows(distribution)

    metering = _sheet(METERING_FALLBACK, "misc(ins-rav)")
    metering_col = _year_columns(metering, year)[0]
    # Due tabelle nello stesso foglio (INS-RAV e RES): si sommano.
    metering_cents = sum(
        float(row[metering_col] or 0)
        for row in metering
        if "altre utenze in bassa tensione" in _row_text(row)
    )

    transmission = _sheet(TRANSMISSION_FALLBACK, "applicate ai clienti finali")
    transmission_col = _year_columns(transmission, year)[-1]
    transmission_cents = float(_low_voltage_row(transmission)[transmission_col])

    uc_rows = low_voltage_band_rows(
        _sheet(CURRENT_ADJUSTMENTS_FALLBACK, "componenti tariffarie uc3 e uc6")
    )
    asos, arim, charges_source = _latest_charge_rows()
    asos_rows = low_voltage_band_rows(asos)
    arim_rows = low_voltage_band_rows(arim)

    tiers = []
    for index, (_, limit) in enumerate(BANDS):
        dist, uc = distribution_rows[index], uc_rows[index]
        charge_a, charge_b = asos_rows[index], arim_rows[index]

        def euro(*cents) -> float:
            return round(sum(float(value or 0) for value in cents) / 100, 6)

        tiers.append(
            {
                "maxKw": limit,
                "traspFixedAnnual": euro(dist[fixed_col], metering_cents, uc[3]),
                "traspPowerAnnualPerKw": euro(dist[power_col], uc[4]),
                "traspEnergyPerKwh": euro(
                    dist[energy_col], transmission_cents, uc[2], uc[5]
                ),
                "oneriFixedAnnual": euro(charge_a[2], charge_b[2]),
                "oneriPowerAnnualPerKw": euro(charge_a[3], charge_b[3]),
                "oneriPerKwh": euro(charge_a[4], charge_b[4]),
            }
        )
    return BusinessValues(
        tiers=tiers,
        sources=[
            DISTRIBUTION_FALLBACK,
            METERING_FALLBACK,
            TRANSMISSION_FALLBACK,
            charges_source,
        ],
    )
