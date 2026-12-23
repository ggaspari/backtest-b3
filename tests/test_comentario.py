from types import SimpleNamespace

import sys
import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient

import comentario
import server
from dados import cache

RESUMO = {"tipo": "backtest", "metricas": [{"nome": "Carteira", "retorno_total": 112.6}]}

# o `claude` falso destes testes é um script de shell
sem_shell = pytest.mark.skipif(sys.platform == "win32", reason="precisa de shell")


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
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    monkeypatch.setattr(comentario, "_programa", lambda: None)  # não usa o login de quem roda os testes
    falso = ClienteFalso(_resposta())
    monkeypatch.setattr(comentario, "_obter_cliente", lambda: falso)
    return falso, TestClient(server.app)


def test_sem_chave_fica_desligado(monkeypatch, tmp_path):
    monkeypatch.setattr(cache, "_pasta", tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    monkeypatch.setattr(comentario, "_programa", lambda: None)  # não usa o login de quem roda os testes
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



# ------------------------------------------------------------------ assinatura via Claude Code
CLAUDE_FALSO = """#!/usr/bin/env python3
import json, os, sys
if sys.argv[1:3] == ["auth", "status"]:
    entrou = os.path.exists(os.path.join(os.environ["HOME"], ".claude", ".credentials.json"))
    print(json.dumps({"loggedIn": entrou})); sys.exit(0 if entrou else 1)
entrada = sys.stdin.read()
registro = {"argv": sys.argv[1:], "home": os.environ.get("HOME"), "tem_api_key": "ANTHROPIC_API_KEY" in os.environ,
            "token": os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"), "cwd": os.getcwd(), "entrada": entrada}
open(os.environ["REGISTRO_CLAUDE"], "w").write(json.dumps(registro))
modo = os.environ.get("MODO_CLAUDE", "ok")
if modo == "ok":
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False,
                      "result": "Primeiro parágrafo.\\n\\nSegundo parágrafo."}))
elif modo == "limite":
    print(json.dumps({"type": "result", "is_error": True, "result": "Claude AI usage limit reached"})); sys.exit(1)
elif modo == "auth":
    print(json.dumps({"type": "result", "is_error": True, "result": "Invalid API key - Please run /login"})); sys.exit(1)
else:
    print("lixo que não é json"); sys.exit(1)
"""


@pytest.fixture
def assinatura(tmp_path, monkeypatch):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    exe = bin_ / "claude"
    exe.write_text(CLAUDE_FALSO)
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:{__import__('os').environ['PATH']}")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat01-teste")
    monkeypatch.setattr(comentario, "_login", None)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "chave-que-nao-deve-ser-usada")
    monkeypatch.setenv("REGISTRO_CLAUDE", str(tmp_path / "registro.json"))
    (tmp_path / "dados").mkdir()
    monkeypatch.setattr(cache, "_pasta", tmp_path / "dados")
    monkeypatch.setattr(comentario, "_obter_cliente", lambda: pytest.fail("não deveria usar a API"))
    return tmp_path, TestClient(server.app)


@sem_shell
def test_assinatura_tem_prioridade_e_roda_claude_code(assinatura):
    tmp, cli = assinatura
    assert comentario.via() == "claude-code"
    d = cli.post("/api/comentario", json={"resumo": RESUMO}).json()
    assert d["texto"] == "Primeiro parágrafo.\n\nSegundo parágrafo." and "assinatura" in d["modelo"]
    reg = __import__("json").loads((tmp / "registro.json").read_text())
    argv = reg["argv"]
    assert argv[:3] == ["-p", "--model", "haiku"]
    assert argv[argv.index("--tools") + 1] == "" and "--output-format" in argv
    assert "recomendação" in argv[argv.index("--system-prompt") + 1]
    assert reg["tem_api_key"] is False                      # a chave da API não vaza para o Claude Code
    assert reg["token"] == "sk-ant-oat01-teste"
    assert reg["home"].endswith("claude-code") and reg["cwd"].endswith("trabalho")
    assert "<resumo>" in reg["entrada"] and "112.6" in reg["entrada"]
    # cache vale para os dois caminhos
    assert cli.post("/api/comentario", json={"resumo": RESUMO}).json()["em_cache"] is True


@sem_shell
@pytest.mark.parametrize("modo,status,trecho", [("limite", 429, "Limite"), ("auth", 502, "setup-token"), ("lixo", 502, "falhou")])
def test_assinatura_erros(assinatura, monkeypatch, modo, status, trecho):
    _, cli = assinatura
    monkeypatch.setenv("MODO_CLAUDE", modo)
    r = cli.post("/api/comentario", json={"resumo": {"modo": modo}})
    assert r.status_code == status and trecho in r.json()["detail"]


@sem_shell
@pytest.mark.parametrize("token", [None, ""])
def test_login_do_claude_code_dispensa_o_token(assinatura, monkeypatch, token):
    tmp, cli = assinatura
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN") if token is None else monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", token)
    assert comentario.via() == "api"                         # sem login ainda: cai na chave
    casa = tmp / "dados" / "claude-code"
    (casa / ".claude").mkdir(parents=True)
    (casa / ".claude" / ".credentials.json").touch()
    assert comentario.via() == "api"                         # resposta anterior vale por alguns segundos
    comentario.esquecer_login()
    assert comentario.via() == "claude-code"
    assert cli.post("/api/comentario", json={"resumo": RESUMO}).json()["texto"].startswith("Primeiro")
    reg = __import__("json").loads((tmp / "registro.json").read_text())
    assert reg["token"] is None and reg["home"] == str(casa) and "--safe-mode" in reg["argv"]
    monkeypatch.setenv("MODO_CLAUDE", "auth")
    r = cli.post("/api/comentario", json={"resumo": {"z": 1}})
    assert r.status_code == 502 and "entre de novo" in r.json()["detail"]


def test_status_do_login_que_falha_nao_derruba_o_app(monkeypatch, tmp_path):
    monkeypatch.setattr(cache, "_pasta", tmp_path)
    monkeypatch.setattr(comentario, "_login", None)
    monkeypatch.setattr(comentario, "_programa", lambda: str(tmp_path / "nao-existe"))
    monkeypatch.setattr(comentario, "_pode_ter_login", lambda: True)
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert comentario.via() is None
