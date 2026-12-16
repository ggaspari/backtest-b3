import math

import pandas as pd
import pytest

import metricas


def test_crescimento_constante():
    idx = pd.date_range("2020-01-01", "2022-01-01", freq="D")
    anos = (idx[-1] - idx[0]).days / 365.25
    valores = pd.Series(1.1 ** ((idx - idx[0]).days / 365.25), index=idx)
    m = metricas.calcular(valores)
    assert m["cagr"] == pytest.approx(0.10, abs=1e-6)
    assert m["retorno_total"] == pytest.approx(1.1 ** anos - 1)
    assert m["max_drawdown"] == pytest.approx(0)
    assert m["sharpe"] is None


def test_drawdown_e_sharpe():
    idx = pd.date_range("2020-01-01", periods=5, freq="B")
    valores = pd.Series([100, 120, 90, 110, 130], index=idx)
    rf = pd.Series(1.0, index=idx)  # taxa livre de risco zero
    m = metricas.calcular(valores, rf)
    assert m["max_drawdown"] == pytest.approx(90 / 120 - 1)
    assert m["data_fundo"] == idx[2].strftime("%Y-%m-%d")
    ret = valores.pct_change().dropna()
    vol = ret.std() * math.sqrt(252)
    assert m["volatilidade"] == pytest.approx(vol)
    assert m["sharpe"] == pytest.approx(ret.mean() * 252 / vol)


def test_retornos_mensais():
    idx = pd.to_datetime(["2023-11-15", "2023-11-30", "2023-12-29", "2024-01-31", "2024-02-15"])
    valores = pd.Series([100, 110, 99, 108.9, 119.79], index=idx)
    linhas = metricas.retornos_mensais(valores)
    assert [l["ano"] for l in linhas] == [2023, 2024]
    nov, dez = linhas[0]["meses"][10], linhas[0]["meses"][11]
    assert nov == pytest.approx(0.10) and dez == pytest.approx(-0.10)
    assert linhas[0]["meses"][:10] == [None] * 10
    assert linhas[0]["total"] == pytest.approx(-0.01)          # 100 -> 99
    assert linhas[1]["meses"][0] == pytest.approx(0.10)        # 99 -> 108,9
    assert linhas[1]["meses"][1] == pytest.approx(0.10)        # mês corrente, parcial
    assert linhas[1]["total"] == pytest.approx(119.79 / 99 - 1)
    # o produto dos meses bate com o retorno total
    import numpy as np
    meses = [m for l in linhas for m in l["meses"] if m is not None]
    assert np.prod([1 + m for m in meses]) == pytest.approx(119.79 / 100)


def test_correlacao():
    import numpy as np
    rng = np.random.default_rng(7)
    idx = pd.date_range("2022-01-03", periods=300, freq="B")
    r = rng.normal(0, 0.01, 300)
    a = pd.Series(100 * np.cumprod(1 + r), index=idx)
    b = pd.Series(50 * np.cumprod(1 + r), index=idx)            # mesmos retornos: +1
    c = pd.Series(80 * np.cumprod(1 - r), index=idx)            # retornos opostos: perto de -1
    d = pd.Series(10 * np.cumprod(1 + r[:30]), index=idx[:30])  # poucos dias em comum
    res = metricas.correlacao({"A": a, "B": b, "C": c, "D": d})
    m = dict(zip(res["nomes"], res["matriz"]))
    assert m["A"][0] == pytest.approx(1)
    assert m["A"][1] == pytest.approx(1)
    assert m["A"][2] == pytest.approx(-1, abs=0.01)
    assert m["A"][3] is None  # menos de 60 retornos em comum
    assert res["matriz"][1][2] == res["matriz"][2][1]  # simétrica


def test_tir_sem_aportes_e_a_taxa_composta():
    d0, d1 = pd.Timestamp("2020-01-01"), pd.Timestamp("2022-01-01")
    anos = (d1 - d0).days / 365.25
    assert metricas.tir([(d0, 100.0)], d1, 121.0) == pytest.approx(1.21 ** (1 / anos) - 1, abs=1e-8)


def test_tir_com_aportes_crescendo_a_taxa_fixa():
    # tudo rende 1% ao mês; a TIR anual tem que ser 1,01^12 - 1, independentemente dos aportes
    datas = pd.date_range("2020-01-01", periods=25, freq="MS")
    taxa_dia = 1.01 ** (12 / 365.25) - 1
    entradas = [(datas[0], 1000.0)] + [(d, 200.0) for d in datas[1:-1]]
    final = sum(v * (1 + taxa_dia) ** (datas[-1] - d).days for d, v in entradas)
    assert metricas.tir(entradas, datas[-1], final) == pytest.approx(1.01 ** 12 - 1, abs=1e-6)
