import numpy as np
import pandas as pd
import pytest

import motor


def _serie(valores, inicio="2020-01-01", freq="B"):
    return pd.Series(valores, index=pd.date_range(inicio, periods=len(valores), freq=freq), dtype=float)


def test_janela_usa_ativo_mais_novo_e_mais_antigo_no_fim():
    a = _serie(range(1, 101), "2020-01-01")
    b = _serie(range(1, 51), "2020-03-02")
    j = motor.calcular_janela({"A": a, "B": b})
    assert j.inicio == b.index[0] and j.limitante_inicio == "B"
    assert j.fim == min(a.index[-1], b.index[-1])


def test_janela_sem_periodo_comum():
    a = _serie([1, 2, 3], "2020-01-01")
    b = _serie([1, 2, 3], "2021-01-01")
    with pytest.raises(ValueError):
        motor.calcular_janela({"A": a, "B": b})


def test_alinhar_preenche_lacunas_com_ultimo_preco():
    a = _serie([10, 11, 12, 13])
    b = a.drop(a.index[2]) * 2
    df = motor.alinhar({"A": a, "B": b}, a.index[0], a.index[-1])
    assert len(df) == 4
    assert df["B"].iloc[2] == df["B"].iloc[1]


def test_pesos_de_valores():
    pesos, total = motor.pesos_de_valores({"A": 3000, "B": 1000})
    assert total == 4000
    assert pesos == {"A": 0.75, "B": 0.25}
    with pytest.raises(ValueError):
        motor.pesos_de_valores({"A": 0})


def test_comprar_e_segurar():
    df = pd.DataFrame({"A": [10, 20, 20], "B": [10, 10, 5]}, index=pd.date_range("2020-01-01", periods=3))
    valor, finais = motor.simular(df, {"A": 0.5, "B": 0.5}, 1000)
    assert valor.tolist() == pytest.approx([1000, 1500, 1250])
    assert finais["A"] == pytest.approx(1000 / 1250)


def test_pesos_precisam_somar_um():
    df = pd.DataFrame({"A": [1, 2]}, index=pd.date_range("2020-01-01", periods=2))
    with pytest.raises(ValueError):
        motor.simular(df, {"A": 0.9}, 100)


def test_rebalanceamento_mensal_volta_aos_pesos():
    # A dobra em janeiro e fica parada; B parado. Em fev, A cai à metade.
    idx = pd.to_datetime(["2020-01-02", "2020-01-31", "2020-02-03", "2020-02-28"])
    df = pd.DataFrame({"A": [10, 20, 20, 10], "B": [10, 10, 10, 10]}, index=idx)

    bh, _ = motor.simular(df, {"A": 0.5, "B": 0.5}, 100, "nenhum")
    assert bh.iloc[-1] == pytest.approx(100)  # A voltou a 10

    reb, finais = motor.simular(df, {"A": 0.5, "B": 0.5}, 100, "M")
    # fim de jan: 150, rebalanceia 75/75; A cai à metade -> 37,5 + 75
    assert reb.loc["2020-01-31"] == pytest.approx(150)
    assert reb.iloc[-1] == pytest.approx(112.5)
    assert finais["A"] == pytest.approx(37.5 / 112.5)
    assert len(reb) == len(df)


@pytest.mark.parametrize("freq,esperados", [("M", 11), ("Q", 3), ("S", 1), ("A", 0)])
def test_quantidade_de_rebalanceamentos(freq, esperados):
    idx = pd.date_range("2021-01-04", "2021-12-31", freq="B")
    pontos = motor._pontos_rebalanceamento(idx, freq)
    assert len(pontos) == esperados + 1  # + primeiro dia


# ------------------------------------------------------------------ aportes
def test_datas_de_aporte_comecam_no_periodo_seguinte():
    idx = pd.bdate_range("2021-01-15", "2021-04-30")
    datas = motor.datas_de_aporte(idx, "M")
    assert [d.strftime("%Y-%m-%d") for d in datas] == ["2021-02-01", "2021-03-01", "2021-04-01"]
    assert len(motor.datas_de_aporte(idx, "Q")) == 1  # só abril


def test_aporte_vai_para_o_ativo_abaixo_do_peso():
    idx = pd.to_datetime(["2021-01-29", "2021-02-01"])
    # A dobra antes do aporte: carteira fica 2/3 A, 1/3 B; alvo é 50/50
    df = pd.DataFrame({"A": [10, 20], "B": [10, 10]}, index=idx)
    r = motor.simular_completo(df, {"A": 0.5, "B": 0.5}, 100, aporte=30, freq_aporte="M")
    # antes do aporte: A=100, B=50; alvo com 180 = 90/90 -> só B está abaixo (faltam 40); o aporte de 30 vai todo para B
    assert r.valor.iloc[-1] == pytest.approx(180)
    assert r.pesos_finais["B"] == pytest.approx(80 / 180)
    assert r.fluxos == [(idx[1], 30.0)]
    assert r.aportado.tolist() == [100, 130]


def test_cotas_nao_sao_afetadas_por_aportes():
    idx = pd.bdate_range("2021-01-04", "2021-06-30")
    precos = pd.DataFrame({"A": np.linspace(10, 15, len(idx))}, index=idx)
    r = motor.simular_completo(precos, {"A": 1.0}, 1000, aporte=500, freq_aporte="M")
    # com um ativo só, a cota acompanha o preço, não importa quanto se aporta
    assert r.cotas.iloc[-1] == pytest.approx(1000 * 15 / 10)
    assert r.valor.iloc[-1] > r.cotas.iloc[-1]  # o patrimônio inclui os aportes
    assert r.aportado.iloc[-1] == pytest.approx(1000 + 500 * 5)


def test_sem_aporte_igual_a_simulacao_antiga():
    idx = pd.bdate_range("2020-01-01", "2021-12-31")
    rng = np.random.default_rng(3)
    precos = pd.DataFrame({"A": 10 * np.cumprod(1 + rng.normal(0, .01, len(idx))),
                           "B": 20 * np.cumprod(1 + rng.normal(0, .01, len(idx)))}, index=idx)
    r = motor.simular_completo(precos, {"A": .3, "B": .7}, 100, "Q")
    assert r.valor.equals(r.cotas) or np.allclose(r.valor, r.cotas)
    assert r.fluxos == []


def test_aplicar_fluxos_no_indice():
    idx = pd.to_datetime(["2021-01-04", "2021-02-01", "2021-03-01"])
    indice = pd.Series([1.0, 2.0, 2.0], index=idx)
    pat = motor.aplicar_fluxos(indice, 100, [(idx[1], 50.0)])
    assert pat.tolist() == pytest.approx([100, 250, 250])
