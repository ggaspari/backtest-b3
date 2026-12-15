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
