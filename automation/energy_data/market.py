from __future__ import annotations

from .arera_market import AreraMarketValues, fetch_arera_market_values

MarketValues = AreraMarketValues


def fetch_market_values() -> MarketValues:
    """Indici ufficiali: PUN dal GME, PSV (CMEM,m) da ARERA.

    Il CSV del Portale Offerte usato in origine risponde 403 agli automatismi.
    """
    return fetch_arera_market_values()
