from __future__ import annotations

import re
from dataclasses import dataclass
from io import BytesIO
from urllib.parse import urljoin

from pypdf import PdfReader

from .http_client import get_bytes, soup

ADM_RATES_PAGE = "https://www.adm.gov.it/portale/aliquote-accisa-nazionali"


@dataclass(frozen=True)
class TaxValues:
    electricity_excise_per_kwh: float
    electricity_free_kwh_per_month: float
    gas_excise_tiers: list[dict[str, float]]
    domestic_vat: float
    business_vat: float
    source: str


def _number(value: str) -> float:
    return float(value.replace(".", "").replace(",", "."))


def _extract_pdf_text(pdf: bytes) -> str:
    reader = PdfReader(BytesIO(pdf))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def parse_adm_rates(text: str, source: str) -> TaxValues:
    normalized = " ".join(text.replace("\xa0", " ").split())
    electricity_match = re.search(
        r"([0-9]+,[0-9]+)\s*per ogni kWh",
        normalized,
        flags=re.IGNORECASE,
    )
    if not electricity_match:
        raise ValueError("Accisa elettrica domestica non trovata nel PDF ADM")

    gas_start = normalized.lower().find("consumi fino a 120")
    gas_end = normalized.lower().find("gas naturale territori", gas_start)
    if gas_end < 0:
        gas_end = normalized.lower().find("accise sull", gas_start)
    if gas_start < 0 or gas_end <= gas_start:
        raise ValueError("Sezione accise gas non trovata nel PDF ADM")
    gas_section = normalized[gas_start:gas_end]

    expected = [
        (120.0, r"fino a 120.{0,100}?([0-9]+,[0-9]+)\s*per m"),
        (480.0, r"120.{0,200}?480.{0,100}?([0-9]+,[0-9]+)\s*per m"),
        (1560.0, r"480.{0,200}?1560.{0,100}?([0-9]+,[0-9]+)\s*per m"),
        (999999.0, r"superiori a 1560.{0,100}?([0-9]+,[0-9]+)\s*per m"),
    ]
    tiers: list[dict[str, float]] = []
    for limit, pattern in expected:
        match = re.search(pattern, gas_section, flags=re.IGNORECASE)
        if not match:
            raise ValueError(f"Aliquota gas fino a {limit:g} Smc non trovata")
        tiers.append({"limit": limit, "rate": _number(match.group(1))})

    return TaxValues(
        electricity_excise_per_kwh=_number(electricity_match.group(1)),
        # L'esenzione domestica deriva dal regime fiscale, non dalla tabella aliquote.
        electricity_free_kwh_per_month=150.0,
        gas_excise_tiers=tiers,
        domestic_vat=0.10,
        business_vat=0.22,
        source=source,
    )


def fetch_tax_values() -> TaxValues:
    page = soup(ADM_RATES_PAGE)
    pdf_links = [
        urljoin(ADM_RATES_PAGE, anchor.get("href", ""))
        for anchor in page.select("a[href]")
        if "aliquote nazionali" in anchor.get_text(" ", strip=True).lower()
        and ".pdf" in anchor.get("href", "").lower()
    ]
    if not pdf_links:
        raise RuntimeError("PDF aliquote nazionali ADM non trovato")
    source = pdf_links[0]
    return parse_adm_rates(_extract_pdf_text(get_bytes(source)), source)
