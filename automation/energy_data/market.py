from __future__ import annotations

import csv
from dataclasses import dataclass
from io import StringIO

from .http_client import get_text, links, parse_it_number

OPEN_DATA_PAGE = (
    "https://www.ilportaleofferte.it/portaleOfferte/it/open-data.page"
)


@dataclass(frozen=True)
class MarketValues:
    period: str
    pun: float
    psv: float
    source: str


def parse_market_csv(content: str, source: str) -> MarketValues:
    rows = list(csv.DictReader(StringIO(content.lstrip("\ufeff")), delimiter=";"))
    valid = [
        row
        for row in rows
        if row.get("AnnoMese", "").strip().isdigit()
        and row.get("PUN (€/kWh)", "").strip()
        and row.get("PSV (€/Smc)", "").strip()
    ]
    if not valid:
        # Alcuni server dichiarano una codifica errata per il simbolo euro.
        valid = [
            row
            for row in rows
            if row.get("AnnoMese", "").strip().isdigit()
            and len(row.values()) >= 3
        ]
    if not valid:
        raise ValueError("Il CSV del Portale Offerte non contiene indici validi")

    latest = max(valid, key=lambda row: row["AnnoMese"].strip())
    values = list(latest.values())
    pun_raw = latest.get("PUN (€/kWh)") or values[1]
    psv_raw = latest.get("PSV (€/Smc)") or values[2]
    period_raw = latest["AnnoMese"].strip()
    return MarketValues(
        period=f"{period_raw[:4]}-{period_raw[4:]}",
        pun=parse_it_number(pun_raw),
        psv=parse_it_number(psv_raw),
        source=source,
    )


def fetch_market_values() -> MarketValues:
    csv_links = [
        link
        for link in links(OPEN_DATA_PAGE, suffixes=(".csv",))
        if "/resources/cms/documents/" in link
    ]
    if not csv_links:
        raise RuntimeError("Link al CSV prezzi storici non trovato")
    source = csv_links[0]
    return parse_market_csv(get_text(source), source)
