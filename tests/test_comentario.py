from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient

import comentario
import server
from dados import cache

RESUMO = {"tipo": "backtest", "metricas": [{"nome": "Carteira", "retorno_total": 112.6}]}


class ClienteFalso:
    def __init__(self, resposta=None, erro=None):
        self.chamadas, self.resposta, self.erro = [], resposta, erro
        self.messages = self

    def create(self, **kw):
        self.chamadas.append(kw)
        if self.erro:
            raise self.erro
        return self.resposta


def _resposta(texto="Primeiro parágrafo.", stop="end_turn"):
    return SimpleNamespace(
        stop_reason=stop, model="claude-haiku-5-5",
        content=[SimpleNamespace(type="thinking", thinking="", signature="x"),
                 SimpleNamespace(type="text", text=texto)],
    )


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "_pasta", tmp_path)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "teste")
    falso = ClienteFalso(_resposta())
    monkeypatch.setattr(comentario, "_obter_cliente", lambda: falso)
    return falso, TestClient(server.app)


def test_sem_chave_fica_desligado(monkeypatch, tmp_path):
    monkeypatch.setattr(cache, "_pasta", tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    cli = TestClient(server.app)
    assert cli.get("/api/opcoes").json()["comentario_ia"] is False
    r = cli.post("/api/comentario", json={"resumo": RESUMO})
    assert r.status_code == 503 and "ANTHROPIC_API_KEY" in r.json()["detail"]


def test_gera_e_usa_cache(ambiente):
    falso, cli = ambiente
    assert cli.get("/api/opcoes").json()["comentario_ia"] is True
    d = cli.post("/api/comentario", json={"resumo": RESUMO}).json()
    assert d == {"texto": "Primeiro parágrafo.", "modelo": "claude-haiku-5-5", "em_cache": False}
    kw = falso.chamadas[0]
    assert kw["model"] == "claude-haiku-5-5" and kw["output_config"] == {"effort": "low"}
    assert "temperature" not in kw and "thinking" not in kw
    assert "não faça recomendação" in kw["system"].lower() or "recomendação" in kw["system"]
    assert "<resumo>" in kw["messages"][0]["content"] and "112.6" in kw["messages"][0]["content"]
    # mesmo resumo: vem do cache, sem nova chamada
    d2 = cli.post("/api/comentario", json={"resumo": RESUMO}).json()
    assert d2["em_cache"] is True and len(falso.chamadas) == 1
    # "gerar de novo" ignora o cache
    cli.post("/api/comentario", json={"resumo": RESUMO, "refazer": True})
    assert len(falso.chamadas) == 2


def test_recusa(ambiente, monkeypatch):
    falso, cli = ambiente
    falso.resposta = _resposta("", stop="refusal")
    r = cli.post("/api/comentario", json={"resumo": {"x": 1}})
    assert r.status_code == 422


def test_erros_da_api_viram_mensagens(ambiente):
    falso, cli = ambiente
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    falso.erro = anthropic.APITimeoutError(request=req)
    assert cli.post("/api/comentario", json={"resumo": {"y": 1}}).status_code == 504
    falso.erro = anthropic.AuthenticationError("chave", response=httpx2.Response(401, request=req), body=None)
    r = cli.post("/api/comentario", json={"resumo": {"y": 2}})
    assert r.status_code == 502 and "recusada" in r.json()["detail"]


def test_resumo_grande_demais(ambiente):
    _, cli = ambiente
    r = cli.post("/api/comentario", json={"resumo": {"x": "a" * 70_000}})
    assert r.status_code == 413
