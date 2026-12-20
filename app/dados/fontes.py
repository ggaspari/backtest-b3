"""Ponto único de acesso às séries, com cache."""
from __future__ import annotations

import logging
import time

import pandas as pd

from . import b3, bcb, cache, importacao, yahoo
from .yahoo import TickerSemDados

log = logging.getLogger(__name__)

# chave -> (rótulo, função de download, é aproximação?)
COMPARATIVOS = {
    "IBOV": ("Ibovespa", lambda: yahoo.baixar("^BVSP"), False),
    "CDI": ("CDI", bcb.indice_cdi, False),
    "IPCA": ("IPCA", bcb.indice_ipca, False),
    "IFIX": ("IFIX", lambda: b3.indice("IFIX"), False),
    "IDIV": ("IDIV", lambda: b3.indice("IDIV"), False),
    "SMLL": ("SMLL", lambda: b3.indice("SMLL"), False),
}

# reserva quando a fonte oficial falha: chave -> (rótulo, função)
RESERVAS = {
    "IFIX": ("IFIX ≈ XFIX11", lambda: yahoo.baixar("XFIX11.SA")),
    "IDIV": ("IDIV ≈ DIVO11", lambda: yahoo.baixar("DIVO11.SA")),
    "SMLL": ("SMLL ≈ SMAL11", lambda: yahoo.baixar("SMAL11.SA")),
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
    importada = importacao.obter(t)  # série importada pelo usuário tem prioridade sobre o Yahoo
    if importada is not None:
        return _estender_com_yahoo(t, importada)
    if time.time() - _sem_dados.get(t, 0) < VALIDADE_SEM_DADOS:
        raise TickerSemDados(t)  # evita repetir a espera de ~20s do Yahoo para ticker inexistente
    try:
        return _obter(f"yahoo:{t}", lambda: yahoo.baixar(yahoo.simbolo_yahoo(t)))
    except TickerSemDados:
        _sem_dados[t] = time.time()
        raise


def _estender_com_yahoo(t: str, importada: pd.Series) -> pd.Series:
    """Depois do fim do arquivo importado, segue com as variações do Yahoo (encadeadas no último
    preço importado), para o ticker não ficar parado na data do arquivo."""
    try:
        yh = _obter(f"yahoo:{t}", lambda: yahoo.baixar(yahoo.simbolo_yahoo(t)))
    except Exception:
        return importada
    fim = importada.index.max()
    base = yh[yh.index <= fim]
    depois = yh[yh.index > fim]
    if base.empty or depois.empty or not base.iloc[-1] > 0:
        return importada
    continuacao = depois / base.iloc[-1] * importada.iloc[-1]
    return pd.concat([importada, continuacao])


def _chave_cache(chave: str) -> str:
    # os índices da B3 usam outra chave: até a v8, "cmp:IFIX" guardava o ETF XFIX11,
    # e reaproveitá-la mostraria o ETF com o rótulo de índice oficial
    return f"b3:{chave}" if chave in RESERVAS else f"cmp:{chave}"


def comparativo(chave: str) -> tuple[pd.Series, str, bool, str | None]:
    """(série, rótulo, é aproximação?, aviso). Usa a reserva se a fonte oficial falhar."""
    nome, baixar, aprox = COMPARATIVOS[chave]
    try:
        return _obter(_chave_cache(chave), baixar), nome, aprox, None
    except Exception as exc:
        if chave not in RESERVAS:
            raise
        log.warning("fonte oficial de %s falhou (%s); usando reserva", chave, exc)
        nome_r, baixar_r = RESERVAS[chave]
        aviso = (f"Não foi possível obter o {nome} oficial da B3; usando {nome_r.split('≈ ')[1]} "
                 "(ETF que replica o índice) como aproximação.")
        return _obter(f"cmp:{chave}:reserva", baixar_r), nome_r, True, aviso


def pre_aquecer(rodadas: int = 3, intervalo: float = 60) -> None:
    """Baixa os índices oficiais em segundo plano, para o primeiro backtest não esperar.

    O que falhar é tentado de novo depois de `intervalo` segundos; como o cache é
    por ano, cada rodada só busca os anos que faltaram.
    """
    pendentes = list(RESERVAS)
    for rodada in range(rodadas):
        if rodada:
            time.sleep(intervalo)
        falhas = []
        for chave in pendentes:
            try:
                _obter(_chave_cache(chave), COMPARATIVOS[chave][1])
                log.info("índice %s em cache", chave)
            except Exception as exc:
                log.warning("pré-aquecimento de %s falhou (rodada %d): %s", chave, rodada + 1, exc)
                falhas.append(chave)
        pendentes = falhas
        if not pendentes:
            return
