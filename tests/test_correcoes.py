"""Regressões: erros que mudavam números sem avisar."""
from datetime import datetime

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import metricas
import motor
import server
from dados import cache, fontes, importacao, yahoo


def _em(monkeypatch, *quando):
    monkeypatch.setattr(cache, "agora_brasilia", lambda: datetime(*quando, tzinfo=cache.BRASILIA))


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "_pasta", tmp_path)
    monkeypatch.setattr(fontes, "_falhas", {})
    monkeypatch.setattr(fontes, "_sem_dados", {})


# ------------------------------------------------ pregão em andamento
@pytest.mark.parametrize("hora, ultimo", [((14, 34), "2026-12-18"), ((18, 45), "2026-12-21")])
def test_pregao_do_dia_so_entra_depois_do_fechamento(monkeypatch, hora, ultimo):
    _em(monkeypatch, 2026, 12, 21, *hora)
    s = pd.Series([1.0, 2.0, 3.0], index=pd.to_datetime(["2026-12-17", "2026-12-18", "2026-12-21"]))
    assert yahoo.sem_pregao_aberto(s).index[-1] == pd.Timestamp(ultimo)


def test_ultimo_fechamento_pula_fim_de_semana():
    f = lambda *q: cache.ultimo_fechamento(datetime(*q, tzinfo=cache.BRASILIA)).strftime("%d %H:%M")
    assert f(2026, 12, 21, 10) == "18 18:30"  # segunda de manhã -> sexta
    assert f(2026, 12, 20, 23) == "18 18:30"  # domingo -> sexta
    assert f(2026, 12, 21, 19) == "21 18:30"


def test_cache_vence_no_fechamento(pasta, monkeypatch):
    _em(monkeypatch, 2026, 12, 21, 18, 45)
    baixado = datetime(2026, 12, 21, 14, 34, tzinfo=cache.BRASILIA).timestamp()
    agora = datetime(2026, 12, 21, 18, 45, tzinfo=cache.BRASILIA).timestamp()
    s = pd.Series([1.0], index=pd.to_datetime(["2026-12-18"]))
    monkeypatch.setattr(cache.time, "time", lambda: baixado)
    cache.gravar("x", s)
    monkeypatch.setattr(cache.time, "time", lambda: agora)
    assert cache.ler("x") is None and cache.ler_qualquer("x") is not None
    cache.gravar("x", s)
    assert cache.ler("x") is not None


# ------------------------------------------------ datas do arquivo importado
def _linhas(formato, dias):
    return [["Date", "Price"]] + [[d.strftime(formato), f"{100 + i * 0.1:.2f}"] for i, d in enumerate(dias)]


@pytest.mark.parametrize("formato", ["%m/%d/%Y", "%d/%m/%Y", "%Y-%m-%d", "%m/%d/%y", "%Y-%m-%dT%H:%M"])
def test_formato_da_data_vem_da_coluna_inteira(formato):
    dias = pd.bdate_range("2023-01-02", "2024-12-31")
    linhas = _linhas(formato, dias)
    a = importacao.analisar(linhas)
    s = importacao.extrair(linhas, a, a["sugerida"])
    assert a["linhas"] == len(dias) and a["descartadas"] == 0 and not a["data_ambigua"]
    assert list(s.index) == list(dias) and s.is_monotonic_increasing


def test_linhas_descartadas_e_datas_ambiguas_sao_informadas():
    linhas = _linhas("%d/%m/%Y", pd.bdate_range("2024-01-01", periods=60)) + [["Total", "1"], ["31/02/2024", "5"]]
    assert importacao.analisar(linhas)["descartadas"] == 2
    mensal = _linhas("%d/%m/%Y", pd.date_range("2020-01-02", periods=48, freq="MS") + pd.Timedelta(days=1))
    a = importacao.analisar(mensal)
    assert a["data_ambigua"] and a["formato_data"] == "dd/mm/aaaa"


# ------------------------------------------------ IPCA no mês certo
def test_ipca_mensal_cai_no_proprio_mes():
    fins = pd.date_range("2024-12-31", "2025-12-31", freq="ME")
    ipca = pd.Series(1.005 ** np.arange(len(fins)), index=fins)
    pregoes = pd.bdate_range("2025-01-02", "2025-12-30")  # 31/12 não tem pregão
    a = motor.ancorar_fim_de_mes(ipca, pregoes)
    diario = a.reindex(a.index.union(pregoes)).ffill().reindex(pregoes)
    assert metricas.retornos_mensais(diario)[0]["meses"] == pytest.approx([0.005] * 12)


def test_ipca_nao_e_adiantado_em_mes_incompleto():
    ipca = pd.Series([1.0, 1.01], index=pd.to_datetime(["2025-05-31", "2025-06-30"]))
    a = motor.ancorar_fim_de_mes(ipca, pd.bdate_range("2025-05-01", "2025-06-13"))
    assert list(a.index) == list(pd.to_datetime(["2025-05-30", "2025-06-30"]))


# ------------------------------------------------ Yahoo vazio
def test_yahoo_vazio_usa_cache_vencido(pasta, monkeypatch):
    s = pd.Series([1.0, 2.0], index=pd.to_datetime(["2024-01-02", "2024-01-03"]))
    cache.gravar("yahoo:TEST3", s)
    with cache._conectar() as con:
        con.execute("UPDATE series SET atualizado = 0")
    chamadas = []

    def vazio(simbolo):
        chamadas.append(simbolo)
        raise yahoo.TickerSemDados(simbolo)

    monkeypatch.setattr(yahoo, "baixar", vazio)
    assert len(fontes.preco("TEST3")) == 2 and len(fontes.preco("TEST3")) == 2
    assert len(chamadas) == 1  # espera antes de insistir
    with pytest.raises(yahoo.TickerSemDados):
        fontes.preco("NAOEXISTE3")


# ------------------------------------------------ emenda do arquivo com o Yahoo
def test_importado_e_completado_antes_e_depois(pasta, monkeypatch):
    dias = pd.bdate_range("2024-01-01", periods=100)
    real = pd.Series(100 * 1.01 ** np.arange(100), index=dias)
    importacao.salvar("TEST11", real.iloc[30:71] * 2, "h.csv", "Cota")
    # falta no Yahoo justamente o último dia do arquivo (acontece: IVVB11 em 18/12/2026)
    monkeypatch.setattr(yahoo, "baixar", lambda s: real.drop(dias[70]))
    s = fontes.preco("TEST11")
    assert list(s.index) == list(dias)
    assert s.to_numpy() == pytest.approx((real * 2).to_numpy())


def test_sem_data_em_comum_perto_da_ponta_nao_emenda(pasta, monkeypatch):
    dias = pd.bdate_range("2024-01-01", periods=100)
    real = pd.Series(100 * 1.01 ** np.arange(100), index=dias)
    importacao.salvar("TEST11", real.iloc[:71], "h.csv", "Cota")
    monkeypatch.setattr(yahoo, "baixar", lambda s: real.drop(dias[40:71]))
    assert fontes.preco("TEST11").index[-1] == dias[70]


# ------------------------------------------------ API
def test_data_invalida_e_422():
    cli = TestClient(server.app, raise_server_exceptions=False)
    r = cli.post("/api/backtest", json={"ativos": [{"ticker": "X", "peso": 100}], "inicio": "abc"})
    assert r.status_code == 422


@pytest.mark.parametrize("fim_dados, fim_pedido, avisa", [
    ("2026-12-17", None, True), ("2026-12-18", None, False), ("2026-12-17", "2026-12-10", False), ("2026-11-20", None, False)])
def test_avisa_quando_a_fonte_esta_atrasada(monkeypatch, fim_dados, fim_pedido, avisa):
    _em(monkeypatch, 2026, 12, 22, 14, 5)  # último fechamento: segunda, 21/12
    idx = pd.bdate_range("2025-01-02", fim_dados)
    s = pd.Series(np.linspace(10, 12, len(idx)), index=idx)
    monkeypatch.setattr(fontes, "preco", lambda t: s)
    monkeypatch.setattr(fontes, "comparativo", lambda c: (s, c, False, None))
    d = TestClient(server.app).post("/api/backtest", json={"ativos": [{"ticker": "X", "peso": 100}], "fim": fim_pedido}).json()
    assert any("ainda não tem cotação mais recente" in a for a in d["avisos"]) is avisa
