"""Cache de séries temporais em SQLite.

Guarda cada série inteira (o preço ajustado muda retroativamente a cada provento,
então é mais correto rebaixar a série completa do que só os dias novos).
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

VALIDADE_PADRAO = 12 * 3600  # segundos

# horário de Brasília (sem horário de verão desde 2019); fixo para não depender do fuso do container
BRASILIA = timezone(timedelta(hours=-3))
FECHAMENTO = (18, 30)  # com folga sobre o leilão de fechamento e o atraso do Yahoo

_lock = threading.Lock()


def agora_brasilia() -> datetime:
    return datetime.now(BRASILIA)


def ultimo_fechamento(agora: datetime | None = None) -> datetime:
    """Momento do último fechamento de pregão já ocorrido (feriados contam como dia útil)."""
    agora = agora or agora_brasilia()
    f = agora.replace(hour=FECHAMENTO[0], minute=FECHAMENTO[1], second=0, microsecond=0)
    while f > agora or f.weekday() >= 5:
        f -= timedelta(days=1)
    return f


_pasta: Path | None = None


def pasta_dados() -> Path:
    """Pasta de dados gravável (DATA_DIR, ou uma temporária se não houver permissão)."""
    global _pasta
    if _pasta is None:
        pasta = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parents[2] / "data"))
        try:
            pasta.mkdir(parents=True, exist_ok=True)
            teste = pasta / ".escrita"
            teste.touch()
            teste.unlink()
        except OSError:
            # sem permissão de escrita (ex.: pasta montada como root): cache temporário
            pasta = Path(tempfile.gettempdir()) / "backtest-b3"
            pasta.mkdir(parents=True, exist_ok=True)
            logging.getLogger(__name__).warning("DATA_DIR sem escrita; usando %s", pasta)
        _pasta = pasta
    return _pasta


def _caminho() -> Path:
    return pasta_dados() / "cache.sqlite"


def _conectar() -> sqlite3.Connection:
    con = sqlite3.connect(_caminho(), timeout=30)
    con.execute(
        "CREATE TABLE IF NOT EXISTS series ("
        " chave TEXT PRIMARY KEY, atualizado REAL NOT NULL, dados TEXT NOT NULL)"
    )
    return con


def ler(chave: str, validade: float = VALIDADE_PADRAO) -> pd.Series | None:
    with _lock, _conectar() as con:
        linha = con.execute(
            "SELECT atualizado, dados FROM series WHERE chave = ?", (chave,)
        ).fetchone()
    if not linha or time.time() - linha[0] > validade:
        return None
    if validade != float("inf") and linha[0] < ultimo_fechamento().timestamp():
        return None  # houve um fechamento depois do download: há pregão novo para buscar
    return _desserializar(linha[1])


def ler_qualquer(chave: str) -> pd.Series | None:
    """Lê mesmo vencido (usado como reserva quando a fonte está fora do ar)."""
    return ler(chave, validade=float("inf"))


def gravar(chave: str, serie: pd.Series) -> None:
    dados = json.dumps(
        {"d": [d.strftime("%Y-%m-%d") for d in serie.index], "v": serie.tolist()}
    )
    with _lock, _conectar() as con:
        con.execute(
            "INSERT OR REPLACE INTO series (chave, atualizado, dados) VALUES (?, ?, ?)",
            (chave, time.time(), dados),
        )


def _desserializar(texto: str) -> pd.Series:
    obj = json.loads(texto)
    return pd.Series(obj["v"], index=pd.DatetimeIndex(obj["d"]), dtype=float)
