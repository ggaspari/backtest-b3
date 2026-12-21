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


_falhas: dict[str, float] = {}  # chave -> última falha ao atualizar uma série que está em cache
ESPERA_FALHA = 600  # segundos usando o cache vencido antes de tentar baixar de novo


def _obter(chave: str, baixar) -> pd.Series:
    serie = cache.ler(chave)
    if serie is not None:
        return serie
    antiga = cache.ler_qualquer(chave)
    if antiga is not None and time.time() - _falhas.get(chave, 0) < ESPERA_FALHA:
        return antiga
    try:
        serie = baixar()
    except Exception:  # inclui TickerSemDados: o Yahoo às vezes responde vazio para ticker que existe
        if antiga is not None:
            log.warning("falha ao atualizar %s; usando cache vencido", chave)
            _falhas[chave] = time.time()
            return antiga
        raise
    _falhas.pop(chave, None)
    cache.gravar(chave, serie)
    return serie


def normalizar_ticker(ticker: str) -> str:
    return ticker.strip().upper().removesuffix(".SA")


_sem_dados: dict[str, float] = {}  # ticker -> quando foi visto sem dados
VALIDADE_SEM_DADOS = 600


def preco(ticker: str) -> pd.Series:
    t = normalizar_ticker(ticker)
    importada = importacao.obter(t)  # série importada pelo usuário tem prioridade sobre o Yahoo
    if importada is not None:
        return _completar_com_yahoo(t, importada)
    if time.time() - _sem_dados.get(t, 0) < VALIDADE_SEM_DADOS:
        raise TickerSemDados(t)  # evita repetir a espera de ~20s do Yahoo para ticker inexistente
    try:
        return _obter(f"yahoo:{t}", lambda: yahoo.baixar(yahoo.simbolo_yahoo(t)))
    except TickerSemDados:
        _sem_dados[t] = time.time()
        raise


DISTANCIA_EMENDA = 10  # dias, no máximo, entre a ponta do arquivo e a data usada na emenda


def _completar_com_yahoo(t: str, importada: pd.Series) -> pd.Series:
    """Antes do início e depois do fim do arquivo importado, usa as variações do Yahoo.

    A emenda é feita numa data que existe nas duas séries, a mais próxima de cada ponta, para
    um dia que falte no Yahoo não fazer a mesma variação contar duas vezes."""
    try:
        yh = _obter(f"yahoo:{t}", lambda: yahoo.baixar(yahoo.simbolo_yahoo(t)))
    except Exception:
        return importada
    comuns = importada.index.intersection(yh.index)
    if comuns.empty:
        return importada
    ini, fim = importada.index[0], importada.index[-1]
    folga = pd.Timedelta(days=DISTANCIA_EMENDA)
    partes = [importada]
    if comuns[0] - ini <= folga:
        partes.insert(0, yh[yh.index < ini] / yh[comuns[0]] * importada[comuns[0]])
    if fim - comuns[-1] <= folga:
        partes.append(yh[yh.index > fim] / yh[comuns[-1]] * importada[comuns[-1]])
    return pd.concat([p for p in partes if not p.empty])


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
