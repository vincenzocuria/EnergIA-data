from __future__ import annotations

from io import BytesIO
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from openpyxl import load_workbook
from pypdf import PdfReader

ARERA_BASE = "https://www.arera.it"
TIMEOUT = 30
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
)
REQUEST_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "*/*",
    "Accept-Language": "it-IT,it;q=0.9,en;q=0.8",
}


def get_text(url: str) -> str:
    response = requests.get(
        url,
        timeout=TIMEOUT,
        headers=REQUEST_HEADERS,
    )
    response.raise_for_status()
    response.encoding = response.apparent_encoding
    return response.text


def get_bytes(url: str) -> bytes:
    response = requests.get(
        url,
        timeout=TIMEOUT,
        headers=REQUEST_HEADERS,
    )
    response.raise_for_status()
    return response.content


def soup(url: str) -> BeautifulSoup:
    return BeautifulSoup(get_text(url), "html.parser")


def links(url: str, suffixes: tuple[str, ...] | None = None) -> list[str]:
    page = soup(url)
    found: list[str] = []
    for anchor in page.select("a[href]"):
        href = urljoin(url, anchor.get("href", ""))
        clean = href.lower().split("?", 1)[0]
        if suffixes and not clean.endswith(suffixes):
            continue
        if href not in found:
            found.append(href)
    return found


def workbook(url: str):
    return load_workbook(BytesIO(get_bytes(url)), data_only=True)


def extract_pdf_text(pdf: bytes) -> str:
    reader = PdfReader(BytesIO(pdf))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def parse_it_number(value: object) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace("\xa0", "").replace(" ", "")
    if not text:
        raise ValueError("Valore numerico vuoto")
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    return float(text)


def detail_links(page_url: str) -> list[str]:
    return [
        link
        for link in links(page_url)
        if "/atti-e-provvedimenti/dettaglio/" in link
    ]
