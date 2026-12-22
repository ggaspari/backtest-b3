import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import metricas
import motor
import server
from dados import fontes
from dados.yahoo import TickerSemDados

IDX = pd.bdate_range("2018-01-01", "2024-12-31")
_rng = np.random.default_rng(1)
INDICE = pd.Series(100 * np.cumprod(1 + _rng.normal(0.0004, 0.01, len(IDX))), index=IDX)
NOVO = INDICE[INDICE.index >= "2022-01-03"] / 7  # segue o índice, em outra escala


@pytest.fixture
def cliente(monkeypatch):
    def preco(t):
        t = fontes.normalizar_ticker(t)
        if t == "NOVO11":
            return NOVO
        if t == "VELHO3":
            return pd.Series(np.linspace(10, 20, len(IDX)), index=IDX)
        raise TickerSemDados(t)

    monkeypatch.setattr(fontes, "preco", preco)
    monkeypatch.setattr(fontes, "comparativo", lambda c: (
        INDICE if c == "IDIV" else pd.Series(np.linspace(1, 1.5, len(IDX)), index=IDX), c, False, None))
    return TestClient(server.app)


def test_emenda_reproduz_o_indice():
    s = motor.emendar_antes(NOVO, INDICE)
    assert s.to_numpy() == pytest.approx((INDICE / 7).to_numpy())
    assert motor.emendar_antes(NOVO, INDICE[INDICE.index >= "2023-01-02"]) is NOVO


def test_aderencia():
    a = metricas.aderencia(NOVO, INDICE)
    assert a["correlacao"] == pytest.approx(1) and a["diferenca_ao_ano"] == pytest.approx(0) and a["anos"] == 3.0
    assert metricas.aderencia(NOVO.iloc[:30], INDICE) is None


def test_backtest_com_substituto(cliente):
    ativos = [{"ticker": "NOVO11", "peso": 100, "substituto": "idiv"}]
    d = cliente.post("/api/backtest", json={"ativos": ativos, "comparativos": ["IDIV"]}).json()
    assert d["periodo"]["inicio"] == "2018-01-01"
    m = {x["id"]: x["retorno_total"] for x in d["metricas"]}
    assert m["carteira"] == pytest.approx(m["IDIV"], abs=1e-6)
    assert d["substitutos"][0]["emenda"] == "2022-01-03"
    assert any("NOVO11 só tem cotação desde 03/01/2022" in a and "correlação diária foi 1,00" in a for a in d["avisos"])
    # período só depois da emenda: o substituto não entrou, então nada de aviso
    d = cliente.post("/api/backtest", json={"ativos": ativos, "inicio": "2023-01-02"}).json()
    assert d["substitutos"] == [] and not any("substituto" in a for a in d["avisos"])


def test_janela_e_avaliacao(cliente):
    j = cliente.post("/api/janela", json={"tickers": ["NOVO11"], "substitutos": {"NOVO11": "IDIV"}}).json()
    assert j["inicio"] == "2018-01-01"
    e = cliente.get("/api/substituto?ticker=NOVO11&substituto=IDIV").json()
    assert e["estendeu"] and e["inicio"] == "2018-01-01"
    assert not cliente.get("/api/substituto?ticker=VELHO3&substituto=NOVO11").json()["estendeu"]
    for ruim in ("IPCA", "NOVO11", "XXXX3"):
        assert cliente.get(f"/api/substituto?ticker=NOVO11&substituto={ruim}").status_code == 422


def test_comparar_mesmo_ativo_com_e_sem_substituto(cliente):
    c = [{"nome": n, "ativos": [{"ticker": "NOVO11", "peso": 100, "substituto": s}]}
         for n, s in (("Índice", "IDIV"), ("Outro", "VELHO3"))]
    d = cliente.post("/api/comparar", json={"carteiras": c}).json()
    m = {x["id"]: x["retorno_total"] for x in d["metricas"]}
    assert d["periodo"]["inicio"] == "2018-01-01" and abs(m["c0"] - m["c1"]) > 0.01
    assert len(d["substitutos"]) == 2


def test_carteira_salva_guarda_o_substituto():
    import carteiras
    a = carteiras.DadosCarteira(ativos=[{"ticker": "NOVO11", "peso": 100, "substituto": "IDIV"}])
    assert a.model_dump()["ativos"][0]["substituto"] == "IDIV"
