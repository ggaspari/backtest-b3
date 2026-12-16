"""Verificações de qualidade das séries de preço.

O Yahoo às vezes devolve trechos com o preço congelado (o mesmo valor por meses)
seguidos de um salto, como no B5P211 e no IMAB11 entre 2022 e 2026. O backtest
fica errado sem dar sinal; estas verificações transformam isso em aviso.
"""
from __future__ import annotations

import pandas as pd

MIN_CONGELADO = 15     # pregões seguidos com preço idêntico
SALTO_SUSPEITO = 0.35  # variação diária isolada (em módulo); crises reais raramente passam disso
PICO = 0.25            # salto seguido de outro no sentido oposto, ambos acima disso: erro típico de fonte
                       # (20% pegava os dias de circuit breaker de 03/2020, que foram reais)


def problemas(serie: pd.Series, inicio=None, fim=None) -> list[str]:
    """Lista de descrições de trechos suspeitos (opcionalmente só na janela)."""
    s = serie.dropna()
    if inicio is not None or fim is not None:
        s = s.loc[inicio:fim]
    if len(s) < 2:
        return []
    achados = []

    grupo = (s.diff() != 0).cumsum()
    tamanhos = s.groupby(grupo).size()
    for g in tamanhos[tamanhos >= MIN_CONGELADO].index:
        trecho = s[grupo == g]
        achados.append(
            f"preço congelado em {trecho.iloc[0]:.2f} por {len(trecho)} pregões "
            f"({_d(trecho.index[0])} a {_d(trecho.index[-1])})"
        )

    var = s.pct_change().dropna()
    seguinte = var.shift(-1)
    pico = (var.abs() > PICO) & (seguinte.abs() > PICO) & (var * seguinte < 0)
    marcados = set()
    for data in var.index[pico]:
        prox = var.index[var.index.get_loc(data) + 1]
        achados.append(f"pico de {var[data]:+.0%} em {_d(data)} desfeito no pregão seguinte ({var[prox]:+.0%})")
        marcados.update({data, prox})
    for data, v in var[var.abs() > SALTO_SUSPEITO].items():
        if data not in marcados:
            achados.append(f"variação de {v:+.0%} em {_d(data)}")
    return achados


def _d(ts: pd.Timestamp) -> str:
    return ts.strftime("%d/%m/%Y")
