import numpy as np
import pandas as pd
import pytest

import metricas
import motor

IDX = pd.bdate_range("2021-01-01", "2023-12-29")
_r = np.random.default_rng(3).normal([0.0005, 0.0002, 0.0003], [0.02, 0.003, 0.01], (len(IDX), 3))
PRECOS = pd.DataFrame(50 * np.cumprod(1 + _r, axis=0), index=IDX, columns=["ACAO", "RF", "OURO"])
PESOS = {"ACAO": 0.2, "RF": 0.5, "OURO": 0.3}


@pytest.mark.parametrize("freq, aporte", [("nenhum", 0), ("Q", 0), ("M", 500)])
def test_contribuicoes_somam_o_total(freq, aporte):
    s = motor.simular_completo(PRECOS, PESOS, 10_000, freq, aporte)
    c = metricas.contribuicoes(s.ganhos, s.valor, s.cotas)
    assert sum(x["retorno"] for x in c.values()) == pytest.approx(s.cotas.iloc[-1] / s.cotas.iloc[0] - 1)
    assert sum(x["ganho"] for x in c.values()) == pytest.approx(s.valor.iloc[-1] - s.aportado.iloc[-1])
    assert sum(x["risco"] for x in c.values()) == pytest.approx(1)
    assert sum(s.pesos_medios.values()) == pytest.approx(1)


def test_ativo_volatil_pesa_mais_no_risco_e_protecao_pesa_negativo():
    s = motor.simular_completo(PRECOS, PESOS, 100, "M")
    c = metricas.contribuicoes(s.ganhos, s.valor, s.cotas)
    assert c["ACAO"]["risco"] > 0.5 > s.pesos_medios["ACAO"] and c["RF"]["risco"] < 0.1
    r = PRECOS["ACAO"].pct_change().fillna(0)
    P = pd.DataFrame({"ACAO": PRECOS["ACAO"], "INVERSO": 50 * (1 - r / 2).cumprod()})
    s = motor.simular_completo(P, {"ACAO": 0.6, "INVERSO": 0.4}, 100, "M")
    assert metricas.contribuicoes(s.ganhos, s.valor, s.cotas)["INVERSO"]["risco"] < 0


def test_um_ativo_so_e_carteira_parada():
    s = motor.simular_completo(PRECOS[["ACAO"]], {"ACAO": 1.0}, 100)
    c = metricas.contribuicoes(s.ganhos, s.valor, s.cotas)["ACAO"]
    assert c["risco"] == pytest.approx(1) and c["retorno"] == pytest.approx(PRECOS["ACAO"].iloc[-1] / PRECOS["ACAO"].iloc[0] - 1)
    parado = pd.DataFrame({"X": 10.0}, index=IDX)
    s = motor.simular_completo(parado, {"X": 1.0}, 100)
    assert metricas.contribuicoes(s.ganhos, s.valor, s.cotas)["X"]["risco"] is None
