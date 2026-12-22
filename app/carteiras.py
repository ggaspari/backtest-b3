"""Carteiras salvas no servidor (monousuário: todos que acessam o app veem a mesma lista).

Ficam em carteiras.sqlite, separado do cache de cotações, para que apagar o cache
não apague as carteiras.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from dados.cache import pasta_dados

_lock = threading.Lock()


class AtivoSalvo(BaseModel):
    ticker: str = Field(min_length=1, max_length=20)
    peso: float | None = None
    valor: float | None = None
    substituto: str | None = Field(default=None, max_length=20)  # usado antes de o ativo existir


class DadosCarteira(BaseModel):
    modo: Literal["peso", "valor"] = "peso"
    ativos: list[AtivoSalvo] = Field(min_length=1, max_length=50)
    valor_inicial: float | None = None
    rebalanceamento: Literal["nenhum", "M", "Q", "S", "A"] = "nenhum"
    aporte: float | None = None  # R$ por período (vazio = sem aportes)
    frequencia_aporte: Literal["M", "Q", "S", "A"] = "M"
    comparar_sem_rebalanceamento: bool = False
    comparativos: list[str] = []
    inicio: str | None = None  # None = janela máxima
    fim: str | None = None


class Carteira(BaseModel):
    nome: str = Field(min_length=1, max_length=80)
    dados: DadosCarteira

    @field_validator("nome")
    @classmethod
    def _limpa(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("nome vazio")
        return v


class NomeEmUso(Exception):
    pass


def _conectar() -> sqlite3.Connection:
    con = sqlite3.connect(pasta_dados() / "carteiras.sqlite", timeout=30)
    con.row_factory = sqlite3.Row
    con.execute(
        "CREATE TABLE IF NOT EXISTS carteiras ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " nome TEXT NOT NULL UNIQUE COLLATE NOCASE,"
        " dados TEXT NOT NULL,"
        " criada REAL NOT NULL,"
        " atualizada REAL NOT NULL)"
    )
    return con


def listar() -> list[dict]:
    with _lock, _conectar() as con:
        linhas = con.execute(
            "SELECT id, nome, atualizada FROM carteiras ORDER BY nome COLLATE NOCASE"
        ).fetchall()
    return [{"id": l["id"], "nome": l["nome"], "atualizada": l["atualizada"]} for l in linhas]


def obter(id_: int) -> dict | None:
    with _lock, _conectar() as con:
        l = con.execute("SELECT id, nome, dados, atualizada FROM carteiras WHERE id = ?", (id_,)).fetchone()
    if not l:
        return None
    return {"id": l["id"], "nome": l["nome"], "dados": json.loads(l["dados"]), "atualizada": l["atualizada"]}


def criar(c: Carteira) -> dict:
    agora = time.time()
    try:
        with _lock, _conectar() as con:
            cur = con.execute(
                "INSERT INTO carteiras (nome, dados, criada, atualizada) VALUES (?, ?, ?, ?)",
                (c.nome, c.dados.model_dump_json(), agora, agora),
            )
            novo = cur.lastrowid
    except sqlite3.IntegrityError as exc:
        raise NomeEmUso(c.nome) from exc
    return obter(novo)


def atualizar(id_: int, c: Carteira) -> dict | None:
    try:
        with _lock, _conectar() as con:
            cur = con.execute(
                "UPDATE carteiras SET nome = ?, dados = ?, atualizada = ? WHERE id = ?",
                (c.nome, c.dados.model_dump_json(), time.time(), id_),
            )
            if cur.rowcount == 0:
                return None
    except sqlite3.IntegrityError as exc:
        raise NomeEmUso(c.nome) from exc
    return obter(id_)


def excluir(id_: int) -> bool:
    with _lock, _conectar() as con:
        return con.execute("DELETE FROM carteiras WHERE id = ?", (id_,)).rowcount > 0


def exportar() -> dict:
    with _lock, _conectar() as con:
        linhas = con.execute("SELECT nome, dados FROM carteiras ORDER BY nome COLLATE NOCASE").fetchall()
    return {
        "formato": "backtest-b3-carteiras",
        "versao": 1,
        "exportado_em": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "carteiras": [{"nome": l["nome"], "dados": json.loads(l["dados"])} for l in linhas],
    }


def importar(lista: list[Carteira]) -> dict:
    """Importa sem sobrescrever: nome repetido ganha sufixo " (2)", " (3)"..."""
    criadas, renomeadas = 0, []
    for c in lista:
        nome, n = c.nome, 1
        while True:
            try:
                criar(Carteira(nome=nome, dados=c.dados))
                break
            except NomeEmUso:
                n += 1
                nome = f"{c.nome} ({n})"
        criadas += 1
        if nome != c.nome:
            renomeadas.append({"de": c.nome, "para": nome})
    return {"importadas": criadas, "renomeadas": renomeadas}
