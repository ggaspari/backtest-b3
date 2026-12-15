"""Índices oficiais da B3 (IFIX, IDIV, SMLL) a partir das estatísticas históricas do site.

A B3 publica, por índice e por ano, uma tabela dia x mês com os fechamentos. Anos
fechados não mudam e ficam em cache para sempre; o ano corrente é rebaixado depois
da validade normal do cache. Se algum ano falhar, a série inteira falha (melhor cair
na aproximação por ETF do que mostrar um índice com buraco).
"""
from __future__ import annotations

import base64
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import httpx
import pandas as pd

from . import cache

log = logging.getLogger(__name__)

URL = "https://sistemaswebb3-listados.b3.com.br/indexStatisticsProxy/IndexCall/GetPortfolioDay/{}"
PRIMEIRO_ANO = {"IFIX": 2010, "IDIV": 2005, "SMLL": 2005}
TEMPO_LIMITE = 40
TENTATIVAS = 3
ESPERAS = (2, 5)  # segundos entre tentativas
_simultaneos = threading.BoundedSemaphore(4)  # gentileza com o site da B3


class FalhaB3(Exception):
    pass


def _parametro(indice: str, ano: int) -> str:
    js = json.dumps({"language": "pt-br", "index": indice, "year": str(ano)}, separators=(",", ":"))
    return base64.b64encode(js.encode()).decode()


def _numero(texto: str) -> float:
    return float(texto.replace(".", "").replace(",", "."))


def interpretar(ano: int, resposta: dict) -> pd.Series:
    """Converte a tabela dia x mês da B3 numa série diária."""
    pontos = {}
    for linha in resposta.get("results") or []:
        dia = int(linha.get("day") or 0)
        for mes in range(1, 13):
            valor = linha.get(f"rateValue{mes}")
            if not valor or dia < 1:
                continue
            try:
                pontos[pd.Timestamp(ano, mes, dia)] = _numero(valor)
            except ValueError:  # dia inexistente no mês
                continue
    return pd.Series(pontos, dtype=float).sort_index()


def _baixar_ano(cli: httpx.Client, indice: str, ano: int) -> pd.Series:
    erro = None
    for tentativa in range(TENTATIVAS):
        try:
            with _simultaneos:
                r = cli.get(URL.format(_parametro(indice, ano)))
            r.raise_for_status()
            return interpretar(ano, r.json())
        except (httpx.HTTPError, ValueError) as exc:
            erro = exc
            if tentativa < TENTATIVAS - 1:
                time.sleep(ESPERAS[tentativa])
    raise FalhaB3(f"{indice} {ano}: {type(erro).__name__}: {erro}")


def _ano(cli: httpx.Client, indice: str, ano: int, ano_corrente: int) -> pd.Series:
    chave = f"b3:{indice}:{ano}"
    fechado = ano < ano_corrente
    serie = cache.ler(chave, validade=float("inf") if fechado else cache.VALIDADE_PADRAO)
    if serie is not None:
        return serie
    try:
        serie = _baixar_ano(cli, indice, ano)
    except FalhaB3:
        antiga = cache.ler_qualquer(chave)
        if antiga is not None and not fechado:
            log.warning("B3 fora do ar; usando cache vencido de %s %s", indice, ano)
            return antiga
        raise
    if fechado and serie.empty and ano > PRIMEIRO_ANO[indice]:
        raise FalhaB3(f"{indice} {ano}: ano fechado sem dados")
    cache.gravar(chave, serie)
    return serie


def indice(indice: str) -> pd.Series:
    if indice not in PRIMEIRO_ANO:
        raise ValueError(indice)
    hoje = date.today()
    anos = range(PRIMEIRO_ANO[indice], hoje.year + 1)
    with httpx.Client(timeout=TEMPO_LIMITE, headers={"Accept": "application/json"}) as cli, ThreadPoolExecutor(4) as pool:
        partes = list(pool.map(lambda a: _ano(cli, indice, a, hoje.year), anos))
    serie = pd.concat([p for p in partes if not p.empty]).sort_index()
    serie = serie[~serie.index.duplicated(keep="last")]
    if len(serie) < 20:
        raise FalhaB3(f"{indice}: série vazia")
    return serie
