import os
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import server
from dados import fontes
from dados.yahoo import TickerSemDados

IDX = pd.date_range("2018-01-01", "2024-12-31", freq="B")


def _precos(t):
    import numpy as np
    if t == "NOVA3":
        idx = IDX[IDX >= "2021-01-04"]
        return pd.Series(np.linspace(10, 20, len(idx)), index=idx)
    if t in ("PETR4", "VALE3"):
        base = 10 if t == "PETR4" else 50
        return pd.Series(base * np.linspace(1, 2, len(IDX)), index=IDX)
    raise TickerSemDados(t)


def _comparativo(chave):
    import numpy as np
    nome = fontes.COMPARATIVOS[chave][0]
    if chave == "IFIX":  # começa depois da carteira
        idx = IDX[IDX >= "2020-11-27"]
        return pd.Series(np.linspace(100, 110, len(idx)), index=idx), nome, False, None
    if chave == "SMLL":  # fonte oficial "falhou": veio a reserva
        return pd.Series(np.linspace(1, 1.2, len(IDX)), index=IDX), "SMLL ≈ SMAL11", True, "Não foi possível obter o SMLL oficial da B3."
    return pd.Series(np.linspace(1, 1.5, len(IDX)), index=IDX), nome, False, None


@pytest.fixture
def cliente(monkeypatch):
    monkeypatch.setattr(fontes, "preco", lambda t: _precos(fontes.normalizar_ticker(t)))
    monkeypatch.setattr(fontes, "comparativo", _comparativo)
    return TestClient(server.app)


def test_validar(cliente):
    assert cliente.get("/api/validar?ticker=petr4.sa").json()["ok"] is True
    r = cliente.get("/api/validar?ticker=XXXX3").json()
    assert r["ok"] is False and r["ticker"] == "XXXX3"


def test_janela_limitada_pelo_mais_novo(cliente):
    r = cliente.post("/api/janela", json={"tickers": ["PETR4", "NOVA3"]}).json()
    assert r["inicio"] == "2021-01-04" and r["limitante_inicio"] == "NOVA3"


def test_backtest_pesos(cliente):
    r = cliente.post("/api/backtest", json={
        "modo": "peso",
        "ativos": [{"ticker": "PETR4", "peso": 60}, {"ticker": "VALE3", "peso": 40}],
        "comparativos": ["IBOV", "IFIX"], "rebalanceamento": "M", "comparar_sem_rebalanceamento": True,
    })
    assert r.status_code == 200, r.text
    d = r.json()
    ids = [s["id"] for s in d["series"]]
    assert ids == ["carteira", "carteira_bh", "IBOV", "IFIX"]
    assert d["tem_valor"] is False and d["valor_inicial"] == 100
    ifix = next(s for s in d["series"] if s["id"] == "IFIX")
    cart = next(s for s in d["series"] if s["id"] == "carteira")
    # IFIX começa no valor da carteira nessa data
    i = cart["datas"].index(ifix["datas"][0])
    assert ifix["valores"][0] == pytest.approx(cart["valores"][i], abs=1e-3)
    assert any("IFIX" in a for a in d["avisos"])
    assert cart["valores"][-1] == pytest.approx(200, rel=1e-3)  # ambos dobraram
    assert {m["id"] for m in d["metricas"]} == set(ids)
    assert next(m for m in d["metricas"] if m["id"] == "carteira")["sharpe"] is not None


def test_sem_sharpe_para_cdi_e_ipca(cliente):
    d = cliente.post("/api/backtest", json={
        "ativos": [{"ticker": "PETR4", "peso": 100}], "comparativos": ["CDI", "IPCA", "IBOV"],
    }).json()
    sharpe = {m["id"]: m["sharpe"] for m in d["metricas"]}
    assert sharpe["CDI"] is None and sharpe["IPCA"] is None and sharpe["IBOV"] is not None


def test_backtest_valores_calcula_pesos(cliente):
    d = cliente.post("/api/backtest", json={
        "modo": "valor",
        "ativos": [{"ticker": "PETR4", "valor": 7500}, {"ticker": "VALE3", "valor": 2500}],
    }).json()
    assert d["tem_valor"] is True and d["valor_inicial"] == 10000
    assert [p["inicial"] for p in d["pesos"]] == pytest.approx([0.75, 0.25])


def test_backtest_erros(cliente):
    r = cliente.post("/api/backtest", json={"ativos": [{"ticker": "PETR4", "peso": 90}]})
    assert r.status_code == 422 and "100%" in r.json()["detail"]
    r = cliente.post("/api/backtest", json={"ativos": [{"ticker": "XXXX3", "peso": 100}]})
    assert r.status_code == 422 and "XXXX3" in r.json()["detail"]


def test_inicio_antes_da_janela_e_ajustado(cliente):
    d = cliente.post("/api/backtest", json={
        "ativos": [{"ticker": "PETR4", "peso": 50}, {"ticker": "NOVA3", "peso": 50}],
        "inicio": "2015-01-01",
    }).json()
    assert d["periodo"]["inicio"] == "2021-01-04"
    assert any("NOVA3" in a for a in d["avisos"])


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() != 0, reason="precisa rodar como root")
def test_reduzir_privilegios_entrega_pasta_de_dados():
    import shutil
    import subprocess
    import sys
    import tempfile

    base = Path(tempfile.mkdtemp(dir="/tmp"))  # o tmp_path do pytest não é acessível por outro usuário
    base.chmod(0o755)
    pasta = base / "data"
    pasta.mkdir()
    (pasta / "cache.sqlite").write_text("x")
    codigo = (
        "import os, server; server.reduzir_privilegios(); "
        "open(os.path.join(os.environ['DATA_DIR'], 'novo'), 'w').write('ok'); "
        "print(os.getuid(), os.getgid())"
    )
    env = {**os.environ, "DATA_DIR": str(pasta), "PUID": "1000", "PGID": "1000"}
    r = subprocess.run([sys.executable, "-c", codigo], cwd=Path(server.__file__).parent,
                       env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == ["1000", "1000"]
    for p in (pasta, pasta / "cache.sqlite", pasta / "novo"):
        assert (p.stat().st_uid, p.stat().st_gid) == (1000, 1000)
    shutil.rmtree(base)


def test_comparativo_com_reserva_aparece_marcado(cliente):
    d = cliente.post("/api/backtest", json={"ativos": [{"ticker": "PETR4", "peso": 100}], "comparativos": ["SMLL"]}).json()
    smll = next(x for x in d["series"] if x["id"] == "SMLL")
    assert smll["nome"] == "SMLL ≈ SMAL11" and smll["aproximado"] is True
    assert any("SMLL oficial" in a for a in d["avisos"])


def test_correlacao_no_backtest(cliente):
    d = cliente.post("/api/backtest", json={
        "ativos": [{"ticker": "PETR4", "peso": 50}, {"ticker": "VALE3", "peso": 50}],
        "comparativos": ["IBOV", "CDI"],
    }).json()
    c = d["correlacao"]
    assert c["ativos"] == ["PETR4", "VALE3"]
    assert c["nomes"] == ["PETR4", "VALE3", "Ibovespa"]  # CDI fica de fora
    assert len(c["matriz"]) == 3 and c["matriz"][0][0] == pytest.approx(1)


def _carteira(nome, ativos, rebal="nenhum"):
    return {"nome": nome, "modo": "peso", "rebalanceamento": rebal,
            "ativos": [{"ticker": t, "peso": p} for t, p in ativos]}


def test_comparar_usa_janela_comum(cliente):
    r = cliente.post("/api/comparar", json={
        "carteiras": [
            _carteira("Só Petro", [("PETR4", 100)]),
            _carteira("Mista", [("VALE3", 50), ("NOVA3", 50)], "A"),
        ],
        "comparativos": ["IBOV", "CDI"],
    })
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["modo"] == "comparacao" and d["tem_valor"] is False and d["valor_inicial"] == 100
    # NOVA3 só existe a partir de 2021: as duas carteiras começam ali
    assert d["periodo"]["inicio"] == "2021-01-04"
    assert "Mista (NOVA3)" in d["janela"]["limitante_inicio"]
    assert any("Janela comum" in a for a in d["avisos"])
    ids = [s["id"] for s in d["series"]]
    assert ids == ["c0", "c1", "IBOV", "CDI"]
    for s in d["series"][:2]:
        assert s["datas"][0] == "2021-01-04" and s["valores"][0] == pytest.approx(100)
    assert d["composicao"]["c1"] == "VALE3 50% · NOVA3 50% · anual"
    assert d["correlacao"]["ativos"] == ["Só Petro", "Mista"]
    assert {m["id"] for m in d["metricas"]} == set(ids)
    assert set(d["mensais"]) == set(ids)


def test_comparar_nomes_repetidos_e_limites(cliente):
    d = cliente.post("/api/comparar", json={"carteiras": [
        _carteira("A", [("PETR4", 100)]), _carteira("A", [("VALE3", 100)])]}).json()
    assert [s["nome"] for s in d["series"]] == ["A", "A (2)"]
    # precisa de 2 a 5 carteiras
    assert cliente.post("/api/comparar", json={"carteiras": [_carteira("A", [("PETR4", 100)])]}).status_code == 422
    seis = [_carteira(f"C{i}", [("PETR4", 100)]) for i in range(6)]
    assert cliente.post("/api/comparar", json={"carteiras": seis}).status_code == 422


def test_comparar_erro_aponta_a_carteira(cliente):
    r = cliente.post("/api/comparar", json={"carteiras": [
        _carteira("Boa", [("PETR4", 100)]), _carteira("Ruim", [("PETR4", 60)])]})
    assert r.status_code == 422 and r.json()["detail"].startswith("Ruim:")


# ------------------------------------------------------------------ aportes
def test_aporte_exige_valor_inicial(cliente):
    r = cliente.post("/api/backtest", json={"ativos": [{"ticker": "PETR4", "peso": 100}], "aporte": 500})
    assert r.status_code == 422 and "valor inicial" in r.json()["detail"]


def test_backtest_com_aportes(cliente):
    d = cliente.post("/api/backtest", json={
        "ativos": [{"ticker": "PETR4", "peso": 50}, {"ticker": "VALE3", "peso": 50}],
        "valor_inicial": 10000, "aporte": 1000, "frequencia_aporte": "A", "comparativos": ["IBOV"],
    }).json()
    ap = d["aportes"]
    # 2018-01 a 2024-12: aportes no 1º pregão de 2019..2024
    assert ap["quantidade"] == 6 and ap["total_aportado"] == pytest.approx(16000)
    cart = next(s for s in d["series"] if s["id"] == "carteira")
    ibov = next(s for s in d["series"] if s["id"] == "IBOV")
    assert len(cart["patrimonio"]) == len(cart["valores"]) and len(ibov["patrimonio"]) == len(ibov["valores"])
    assert cart["patrimonio"][-1] > cart["valores"][-1]  # patrimônio inclui os aportes; a cota não
    m = next(x for x in d["metricas"] if x["id"] == "carteira")
    assert m["total_aportado"] == pytest.approx(16000)
    assert m["patrimonio_final"] == pytest.approx(cart["patrimonio"][-1], rel=1e-6)
    assert m["lucro"] == pytest.approx(m["patrimonio_final"] - 16000)
    assert m["tir"] is not None and m["tir"] > 0
    mi = next(x for x in d["metricas"] if x["id"] == "IBOV")
    assert mi["total_aportado"] == pytest.approx(16000)  # mesmos aportes no comparativo


def test_backtest_sem_aporte_nao_muda(cliente):
    d = cliente.post("/api/backtest", json={"ativos": [{"ticker": "PETR4", "peso": 100}], "aporte": 0}).json()
    assert d["aportes"] is None and "patrimonio" not in d["series"][0]


def test_comparar_com_aporte_usa_a_cota(cliente):
    d = cliente.post("/api/comparar", json={"carteiras": [
        {**_carteira("Com aporte", [("PETR4", 50), ("VALE3", 50)]), "valor_inicial": 1000, "aporte": 100},
        _carteira("Sem aporte", [("PETR4", 50), ("VALE3", 50)]),
    ]}).json()
    com, sem = d["series"][0], d["series"][1]
    assert com["valores"][0] == pytest.approx(100) and sem["valores"][0] == pytest.approx(100)
    # PETR4 e VALE3 sobem na mesma proporção: a cota não depende dos aportes
    assert com["valores"][-1] == pytest.approx(sem["valores"][-1], rel=1e-6)
    assert "aporte de R$ 100,00 mensal" in d["composicao"]["c0"]


def test_janelas_moveis_retorno_real_e_tempo_abaixo_do_pico(cliente):
    d = cliente.post("/api/backtest", json={"ativos": [{"ticker": "PETR4", "peso": 100}], "comparativos": ["CDI"]}).json()
    assert [j["anos"] for j in d["janelas_moveis"]] == [1, 2, 3, 5]
    assert set(d["janelas_moveis"][0]["resumo"]) == {"carteira", "CDI"}
    m = {x["id"]: x for x in d["metricas"]}
    # o IPCA entra na conta mesmo sem estar entre os comparativos pedidos
    assert 0 < m["carteira"]["real_ao_ano"] < m["carteira"]["cagr"]
    assert m["carteira"]["abaixo_do_pico"] is None
    assert "IPCA" not in m


def test_comparacao_tem_janelas_moveis(cliente):
    c = [{"nome": n, "ativos": [{"ticker": t, "peso": 100}]} for n, t in (("A", "PETR4"), ("B", "VALE3"))]
    d = cliente.post("/api/comparar", json={"carteiras": c, "comparativos": []}).json()
    assert set(d["janelas_moveis"][0]["resumo"]) == {"c0", "c1"}


def test_pagina_nao_depende_de_cdn(cliente):
    import re
    estaticos = Path(server.__file__).parent / "static"
    html = (estaticos / "index.html").read_text(encoding="utf-8")
    pdf = (estaticos / "pdf.js").read_text(encoding="utf-8")
    urls = re.findall(r'<(?:script|link)[^>]+(?:src|href)="([^"]+)"', html) + re.findall(r'"(vendor/[^"]+)"', pdf)
    assert len(urls) >= 8 and not [u for u in urls if u.startswith(("http", "//"))]
    assert all(cliente.get(f"/{u}").status_code == 200 for u in urls)
    assert cliente.get("/vendor/plotly-basic-2.35.2.min.js").headers["content-encoding"] == "gzip"
