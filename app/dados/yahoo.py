"""Cotações ajustadas (proventos e desdobramentos) via Yahoo Finance."""
from __future__ import annotations

import logging

import pandas as pd

logging.getLogger("yfinance").setLevel(logging.CRITICAL)


class TickerSemDados(Exception):
    pass


def simbolo_yahoo(ticker: str) -> str:
    t = ticker.strip().upper()
    if t.startswith("^") or t.endswith(".SA"):
        return t
    return f"{t}.SA"


def baixar(simbolo: str) -> pd.Series:
    import yfinance as yf

    hist = yf.Ticker(simbolo).history(period="max", auto_adjust=True, actions=False)
    if hist is None or hist.empty or "Close" not in hist:
        raise TickerSemDados(simbolo)
    serie = hist["Close"].dropna()
    serie = serie[serie > 0]
    if serie.empty:
        raise TickerSemDados(simbolo)
    idx = serie.index
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    serie.index = idx.normalize()
    serie = serie[~serie.index.duplicated(keep="last")].sort_index()
    return serie.astype(float)
