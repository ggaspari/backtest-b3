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


def retornos_mensais(valores: pd.Series) -> list[dict]:
    """Retorno de cada mês e de cada ano.

    O primeiro mês (e o primeiro ano) é parcial: conta a partir do primeiro dia da série.
    Retorna [{"ano": 2024, "meses": [12 valores ou None], "total": float}, ...].
    """
    v = valores.dropna()
    if len(v) < 2:
        return []
    fim_mes = v.groupby([v.index.year, v.index.month]).last()
    base = pd.concat([pd.Series([v.iloc[0]]), fim_mes.reset_index(drop=True)]).reset_index(drop=True)
    rets = (base.iloc[1:].values / base.iloc[:-1].values) - 1
    linhas: dict[int, dict] = {}
    for (ano, mes), r in zip(fim_mes.index, rets):
        linha = linhas.setdefault(ano, {"ano": int(ano), "meses": [None] * 12})
        linha["meses"][mes - 1] = float(r)
    fim_ano = v.groupby(v.index.year).last()
    anterior = v.iloc[0]
    for ano, ultimo in fim_ano.items():
        linhas[ano]["total"] = float(ultimo / anterior - 1)
        anterior = ultimo
    return [linhas[a] for a in sorted(linhas)]


def correlacao(series: dict[str, pd.Series], minimo: int = 60) -> dict:
    """Matriz de correlação dos retornos diários (pares calculados nas datas em comum).

    Pares com menos de `minimo` retornos em comum ficam como None.
    """
    rets = pd.DataFrame({k: v.pct_change() for k, v in series.items()}).iloc[1:]
    m = rets.corr(min_periods=minimo)
    nomes = list(series)
    return {
        "nomes": nomes,
        "matriz": [[_limpo(m.loc[a, b]) for b in nomes] for a in nomes],
        "dias": int(rets.dropna(how="all").shape[0]),
    }


def tir(entradas: list[tuple[pd.Timestamp, float]], data_final: pd.Timestamp, valor_final: float) -> float | None:
    """Taxa interna de retorno anual (como a XIRR do Excel).

    `entradas`: dinheiro colocado na carteira (valor inicial e aportes), em datas.
    `valor_final`: patrimônio resgatado em `data_final`.
    """
    if not entradas or valor_final <= 0:
        return None
    d0 = min(d for d, _ in entradas)
    fluxos = [((d - d0).days / 365.25, -v) for d, v in entradas] + [((data_final - d0).days / 365.25, valor_final)]

    def vpl(r):
        return sum(v / (1 + r) ** t for t, v in fluxos)

    baixo, alto = -0.9999, 100.0
    if vpl(baixo) * vpl(alto) > 0:
        return None
    for _ in range(200):  # bisseção: o VPL cai com a taxa (saídas antes, entrada no fim)
        meio = (baixo + alto) / 2
        if vpl(meio) > 0:
            baixo = meio
        else:
            alto = meio
        if alto - baixo < 1e-10:
            break
    return (baixo + alto) / 2
