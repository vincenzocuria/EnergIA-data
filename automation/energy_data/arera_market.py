"""PUN mensile dal GME e PSV mensile (CMEM,m) da ARERA."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date

from .http_client import extract_pdf_text, get_bytes, parse_it_number, soup

GME_MONTHLY_PDF = (
    "https://www.mercatoelettrico.org/Portals/0/Documents/it-IT/"
    "{month}_Dati_di_sintesi_mensile.pdf"
)
CMEM_PAGE = (
    "https://www.arera.it/area-operatori/prezzi-e-tariffe/"
    "valore-cmemm-vulnerabili"
)
MONTHS = {
    "gennaio": 1,
    "febbraio": 2,
    "marzo": 3,
    "aprile": 4,
    "maggio": 5,
    "giugno": 6,
    "luglio": 7,
    "agosto": 8,
    "settembre": 9,
    "ottobre": 10,
    "novembre": 11,
    "dicembre": 12,
}
HISTORY_MONTHS = 12


@dataclass(frozen=True)
class AreraMarketValues:
    period: str
    pun: float
    psv: float
    source: str
    history: list[dict[str, object]] = field(default_factory=list)


def parse_pun_summary(text: str) -> tuple[str, float]:
    """Legge mese e PUN medio (Baseload, €/MWh) dalla sintesi mensile GME."""
    normalized = " ".join(text.replace("\xa0", " ").split())
    value = re.search(r"Baseload\s+(\d+(?:\.\d{3})*,\d+)", normalized)
    period = re.search(
        rf"Mercato del Giorno Prima\s+({'|'.join(MONTHS)})\s+(\d{{4}})",
        normalized,
        flags=re.IGNORECASE,
    )
    if not value or not period:
        raise ValueError("PUN mensile non trovato nella sintesi GME")
    month = f"{period.group(2)}-{MONTHS[period.group(1).lower()]:02d}"
    return month, parse_it_number(value.group(1)) / 1000


def parse_cmem_table(rows: list[list[str]]) -> dict[str, float]:
    """Righe [mese, €/MWh, €/GJ, €/Smc]; l'anno è su una riga a parte."""
    values: dict[str, float] = {}
    year: str | None = None
    for cells in rows:
        for cell in cells:
            if re.fullmatch(r"20\d{2}", cell.strip()):
                year = cell.strip()
        name = cells[0].strip().lower() if cells else ""
        if year and name in MONTHS and len(cells) >= 4:
            values[f"{year}-{MONTHS[name]:02d}"] = parse_it_number(cells[3])
    if not values:
        raise ValueError("Tabella CMEM,m di ARERA non riconosciuta")
    return values


def _previous_months(today: date, count: int) -> list[str]:
    year, month = today.year, today.month
    months: list[str] = []
    for _ in range(count):
        month -= 1
        if month == 0:
            year, month = year - 1, 12
        months.append(f"{year}-{month:02d}")
    return months


def _fetch_pun(month: str) -> float | None:
    url = GME_MONTHLY_PDF.format(month=month.replace("-", ""))
    try:
        period, value = parse_pun_summary(extract_pdf_text(get_bytes(url)))
    except Exception:
        return None
    return value if period == month else None


def _fetch_psv() -> dict[str, float]:
    page = soup(CMEM_PAGE)
    rows = [
        [cell.get_text(" ", strip=True) for cell in row.select("th,td")]
        for row in page.select("tr")
    ]
    return parse_cmem_table([row for row in rows if row])


def fetch_arera_market_values(today: date | None = None) -> AreraMarketValues:
    # Un mese in più: la sintesi GME esce verso il 20 del mese successivo.
    months = _previous_months(today or date.today(), HISTORY_MONTHS + 1)
    with ThreadPoolExecutor(max_workers=4) as pool:
        pun = dict(zip(months, pool.map(_fetch_pun, months)))
    psv = _fetch_psv()

    common = sorted(
        month for month in months if pun.get(month) and month in psv
    )
    if not common:
        raise RuntimeError("Nessun mese con PUN GME e PSV ARERA pubblicati")
    latest = common[-1]
    return AreraMarketValues(
        period=latest,
        pun=pun[latest],
        psv=psv[latest],
        source=(
            GME_MONTHLY_PDF.format(month=latest.replace("-", ""))
            + " | "
            + CMEM_PAGE
        ),
        history=[
            {
                "month": month,
                "pun": round(pun[month], 6),
                "psv": round(psv[month], 6),
            }
            for month in common[-HISTORY_MONTHS:]
        ],
    )
