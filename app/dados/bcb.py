"""Séries do Banco Central (SGS): CDI diário e IPCA mensal.

As duas viram um índice acumulado (base 1), comparável a um preço.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import httpx
import pandas as pd

URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
CDI = 12     # taxa diária, % ao dia
IPCA = 433   # variação mensal, %
INICIO = 1995  # pós-Plano Real
TENTATIVAS = 4
JANELA_ANOS = 9  # a API aceita no máximo 10 anos por consulta em séries diárias


def _janelas() -> list[tuple[date, date]]:
    hoje = date.today()
    return [
        (date(ano, 1, 1), min(date(ano + JANELA_ANOS - 1, 12, 31), hoje))
        for ano in range(INICIO, hoje.year + 1, JANELA_ANOS)
    ]


def _baixar_janela(cli: httpx.Client, codigo: int, ini: date, fim: date) -> list[dict]:
    ultimo_erro = None
    for tentativa in range(TENTATIVAS):
        params = {
            "formato": "json",
            "dataInicial": ini.strftime("%d/%m/%Y"),
            "dataFinal": fim.strftime("%d/%m/%Y"),
        }
        try:
            r = cli.get(URL.format(codigo=codigo), params=params)
            if r.status_code == 404:  # janela sem dados
                return []
            if r.status_code == 200:
                return r.json()
            ultimo_erro = RuntimeError(f"SGS {codigo}: HTTP {r.status_code}")
            if r.status_code == 304 and (fim.year, fim.month) > (ini.year, ini.month):
                # a API responde 304 quando a data final passa do último dado publicado
                # (ex.: IPCA do mês corrente); recua para o fim do mês anterior
                fim = fim.replace(day=1) - timedelta(days=1)
                continue
        except httpx.HTTPError as exc:
            ultimo_erro = exc
        time.sleep(1 + tentativa * 2)
    raise ultimo_erro


def _baixar_sgs(codigo: int) -> pd.Series:
    # a API às vezes responde 304 sem corpo; pedir sem cache e tentar de novo resolve
    headers = {"Accept": "application/json", "Cache-Control": "no-cache"}
    with httpx.Client(timeout=60, headers=headers) as cli, ThreadPoolExecutor(4) as pool:
        partes = pool.map(lambda j: _baixar_janela(cli, codigo, *j), _janelas())
        registros = [r for parte in partes for r in parte]
    if not registros:
        raise RuntimeError(f"SGS {codigo} sem dados")
    df = pd.DataFrame(registros)
    idx = pd.to_datetime(df["data"], format="%d/%m/%Y")
    serie = pd.Series(pd.to_numeric(df["valor"]).values, index=idx, dtype=float)
    return serie[~serie.index.duplicated(keep="last")].sort_index()


def indice_cdi() -> pd.Series:
    taxa = _baixar_sgs(CDI) / 100
    # a taxa publicada para o dia d rende de d para o próximo dia útil
    return (1 + taxa).cumprod().shift(1).fillna(1.0)


def indice_ipca() -> pd.Series:
    var = _baixar_sgs(IPCA) / 100
    indice = (1 + var).cumprod()
    # a variação do mês M fica "realizada" no fim do mês M
    indice.index = indice.index + pd.offsets.MonthEnd(0)
    base = pd.Series([1.0], index=[indice.index[0] - pd.offsets.MonthEnd(1)])
    return pd.concat([base, indice])
