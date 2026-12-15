"""Métricas de risco e retorno sobre uma série de valores diários."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

PREGOES_ANO = 252


def calcular(valores: pd.Series, indice_rf: pd.Series | None = None) -> dict:
    valores = valores.dropna()
    ini, fim = valores.index[0], valores.index[-1]
    anos = (fim - ini).days / 365.25
    total = valores.iloc[-1] / valores.iloc[0] - 1
    cagr = (1 + total) ** (1 / anos) - 1 if anos > 0 else math.nan

    ret = valores.pct_change().dropna()
    vol = float(ret.std(ddof=1) * math.sqrt(PREGOES_ANO)) if len(ret) > 1 else math.nan

    sharpe = math.nan
    if indice_rf is not None and vol and vol > 1e-4:
        rf = indice_rf.reindex(valores.index).ffill().pct_change().reindex(ret.index).fillna(0)
        excesso = ret - rf
        sharpe = float(excesso.mean() * PREGOES_ANO / vol)

    pico = valores.cummax()
    dd = valores / pico - 1
    max_dd = float(dd.min())
    data_fundo = dd.idxmin()

    return {
        "inicio": ini.strftime("%Y-%m-%d"),
        "fim": fim.strftime("%Y-%m-%d"),
        "valor_final": float(valores.iloc[-1]),
        "retorno_total": float(total),
        "cagr": _limpo(cagr),
        "volatilidade": _limpo(vol),
        "sharpe": _limpo(sharpe),
        "max_drawdown": max_dd,
        "data_fundo": data_fundo.strftime("%Y-%m-%d"),
    }


def _limpo(x):
    return None if x is None or not np.isfinite(x) else float(x)
