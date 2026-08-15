from __future__ import annotations

import re
from dataclasses import dataclass

from .http_client import extract_pdf_text, get_bytes, links, soup

VIGILANCE_PAGE = "https://www.arera.it/vigilanza-energetica"
PRESS_PAGE = "https://www.arera.it/comunicati-stampa"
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
MONTH_PATTERN = "|".join(MONTHS)


@dataclass(frozen=True)
class AreraMarketValues:
    period: str
    pun: float
    psv: float
    source: str


def _period(month: str, year: str) -> str:
    return f"{year}-{MONTHS[month.lower()]:02d}"


def parse_pun_bulletin(text: str) -> tuple[str, float]:
    normalized = " ".join(text.replace("\xa0", " ").split())
    pun_match = re.search(
        r"PUN\s+index\s+GME(?:\(\d+\))?\s+"
        r"((?:\d+,\d+\s+){2,}\d+,\d+)",
        normalized,
        flags=re.IGNORECASE,
    )
    if not pun_match:
        raise ValueError("PUN mensile non trovato nel bollettino ARERA")
    values = re.findall(r"\d+,\d+", pun_match.group(1))
    if len(values) < 2:
        raise ValueError("Serie PUN incompleta nel bollettino ARERA")

    period_matches = re.findall(
        rf"({MONTH_PATTERN})\s+(\d{{4}})\s*\(\d+\)",
        normalized[: pun_match.start()],
        flags=re.IGNORECASE,
    )
    if not period_matches:
        raise ValueError("Periodo PUN non trovato nel bollettino ARERA")
    month, year = period_matches[-1]
    monthly_eur_mwh = float(values[-2].replace(",", "."))
    return _period(month, year), monthly_eur_mwh / 1000


def parse_psv_release(text: str) -> tuple[str, float]:
    normalized = " ".join(text.replace("\xa0", " ").split())
    period_match = re.search(
        rf"(?:mese di|per)\s+({MONTH_PATTERN})\s+(\d{{4}})",
        normalized,
        flags=re.IGNORECASE,
    )
    value_match = re.search(
        r"Componente\s+CMEM,m\s+"
        r"\d+,\d+\s+(\d+,\d+)\s+\d+,\d+",
        normalized,
        flags=re.IGNORECASE,
    )
    if not period_match or not value_match:
        raise ValueError("PSV mensile non trovato nel comunicato ARERA")
    return (
        _period(period_match.group(1), period_match.group(2)),
        float(value_match.group(1).replace(",", ".")),
    )


def _latest_pun() -> tuple[str, float, str]:
    bulletins = [
        url
        for url in links(VIGILANCE_PAGE, suffixes=(".pdf",))
        if "Bollettino_vigilanza_energetica_" in url
        and re.search(r"\d{8}\.pdf", url)
    ]
    if not bulletins:
        raise RuntimeError("Bollettini ARERA non trovati")
    source = max(
        bulletins,
        key=lambda url: re.search(r"(\d{8})\.pdf", url).group(1),
    )
    return (*parse_pun_bulletin(extract_pdf_text(get_bytes(source))), source)


def _latest_psv() -> tuple[str, float, str]:
    candidates = [
        url
        for url in links(PRESS_PAGE)
        if "/comunicati-stampa/dettaglio/" in url
        and "gas-arera-comunica" in url
        and "materia-prima" in url
    ]
    parsed: list[tuple[str, float, str]] = []
    for source in candidates[:12]:
        try:
            text = soup(source).get_text(" ", strip=True)
            period, value = parse_psv_release(text)
            parsed.append((period, value, source))
        except Exception:
            continue
    if not parsed:
        raise RuntimeError("Comunicati PSV ARERA non trovati")
    return max(parsed, key=lambda item: item[0])


def fetch_arera_market_values() -> AreraMarketValues:
    pun_period, pun, pun_source = _latest_pun()
    psv_period, psv, psv_source = _latest_psv()
    if pun_period != psv_period:
        raise ValueError(
            f"Periodi ARERA disallineati: PUN {pun_period}, PSV {psv_period}"
        )
    return AreraMarketValues(
        period=pun_period,
        pun=pun,
        psv=psv,
        source=f"{pun_source} | {psv_source}",
    )
