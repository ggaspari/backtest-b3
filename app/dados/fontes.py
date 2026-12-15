"""Ponto único de acesso às séries, com cache."""
from __future__ import annotations

import logging
import time

import pandas as pd

from . import bcb, cache, yahoo
from .yahoo import TickerSemDados

log = logging.getLogger(__name__)

# chave -> (rótulo, função de download, é aproximação?)
COMPARATIVOS = {
    "IBOV": ("Ibovespa", lambda: yahoo.baixar("^BVSP"), False),
    "CDI": ("CDI", bcb.indice_cdi, False),
    "IPCA": ("IPCA", bcb.indice_ipca, False),
    "IFIX": ("IFIX ≈ XFIX11", lambda: yahoo.baixar("XFIX11.SA"), True),
    "IDIV": ("IDIV ≈ DIVO11", lambda: yahoo.baixar("DIVO11.SA"), True),
    "SMLL": ("SMLL ≈ SMAL11", lambda: yahoo.baixar("SMAL11.SA"), True),
}


def _obter(chave: str, baixar) -> pd.Series:
    serie = cache.ler(chave)
    if serie is not None:
        return serie
    try:
        serie = baixar()
    except TickerSemDados:
        raise
    except Exception:
        antiga = cache.ler_qualquer(chave)
        if antiga is not None:
            log.warning("falha ao atualizar %s; usando cache vencido", chave)
            return antiga
        raise
    cache.gravar(chave, serie)
    return serie


def normalizar_ticker(ticker: str) -> str:
    return ticker.strip().upper().removesuffix(".SA")


_sem_dados: dict[str, float] = {}  # ticker -> quando foi visto sem dados
VALIDADE_SEM_DADOS = 3600


def preco(ticker: str) -> pd.Series:
    t = normalizar_ticker(ticker)
    if time.time() - _sem_dados.get(t, 0) < VALIDADE_SEM_DADOS:
        raise TickerSemDados(t)  # evita repetir a espera de ~20s do Yahoo para ticker inexistente
    try:
        return _obter(f"yahoo:{t}", lambda: yahoo.baixar(yahoo.simbolo_yahoo(t)))
    except TickerSemDados:
        _sem_dados[t] = time.time()
        raise


def comparativo(chave: str) -> pd.Series:
    _, baixar, _ = COMPARATIVOS[chave]
    return _obter(f"cmp:{chave}", baixar)
