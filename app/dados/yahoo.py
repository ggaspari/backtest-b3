"""Cotações ajustadas (proventos e desdobramentos) via Yahoo Finance.

Cada download roda num processo separado com limite de tempo: o yfinance mantém
uma sessão única com trava global, e uma chamada presa pendurava todas as
seguintes até reiniciar o container. Num subprocesso, a chamada presa é morta
e o servidor segue respondendo.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path

import pandas as pd

from . import cache

log = logging.getLogger(__name__)

TEMPO_LIMITE = int(os.environ.get("YAHOO_TIMEOUT", "45"))  # segundos por download
_simultaneos = threading.BoundedSemaphore(int(os.environ.get("YAHOO_PARALELO", "3")))


class TickerSemDados(Exception):
    pass


class FalhaYahoo(Exception):
    pass


def simbolo_yahoo(ticker: str) -> str:
    t = ticker.strip().upper()
    if t.startswith("^") or t.endswith(".SA"):
        return t
    return f"{t}.SA"


def _comando_worker(simbolo: str) -> list[str]:
    if getattr(sys, "frozen", False):  # executável do Windows: não há python; ele mesmo faz o papel do worker
        return [sys.executable, "--yahoo-worker", simbolo]
    return [sys.executable, "-m", "dados.yahoo_worker", simbolo]


def baixar(simbolo: str) -> pd.Series:
    with _simultaneos:
        try:
            r = subprocess.run(
                _comando_worker(simbolo),
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True,
                text=True,
                timeout=TEMPO_LIMITE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # Windows: sem piscar um console
            )
        except subprocess.TimeoutExpired as exc:
            log.warning("Yahoo não respondeu em %ss para %s", TEMPO_LIMITE, simbolo)
            raise FalhaYahoo(f"o Yahoo Finance não respondeu em {TEMPO_LIMITE}s") from exc
    if r.returncode == 3:
        raise TickerSemDados(simbolo)
    if r.returncode != 0:
        log.warning("falha no download de %s: %s", simbolo, r.stderr.strip()[-500:])
        raise FalhaYahoo(r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "erro desconhecido")
    obj = json.loads(r.stdout)
    serie = pd.Series(obj["v"], index=pd.DatetimeIndex(obj["d"]), dtype=float)
    serie = sem_pregao_aberto(serie)
    if serie.empty:
        raise TickerSemDados(simbolo)
    return serie


def sem_pregao_aberto(serie: pd.Series) -> pd.Series:
    """Tira o dia de hoje enquanto o pregão não fechou: o Yahoo devolve o preço do momento
    como se fosse o fechamento."""
    limite = pd.Timestamp(cache.ultimo_fechamento().date())
    hoje = pd.Timestamp(cache.agora_brasilia().date())
    return serie[(serie.index < hoje) | (serie.index <= limite)]


def baixar_direto(simbolo: str) -> pd.Series:
    """Download no próprio processo (usado pelo worker)."""
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)
    import yfinance as yf

    hist = yf.Ticker(simbolo).history(period="max", auto_adjust=True, actions=False, timeout=20)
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
