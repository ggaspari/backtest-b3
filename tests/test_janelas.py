import numpy as np
import pandas as pd
import pytest

import metricas

IDX = pd.bdate_range("2019-01-01", "2023-12-29")


def _taxa(aa, idx=IDX):
    return pd.Series(100 * (1 + aa) ** ((idx - idx[0]).days / 365.25), index=idx)


def test_retorno_movel_e_ao_ano_e_usa_datas_do_calendario():
    v = _taxa(0.10)
    for anos in (1, 3):
        m = metricas.retornos_moveis(v, anos)
        assert m["retorno"].to_numpy() == pytest.approx(0.10, abs=1.5e-3)  # janela começa até 3 dias antes
        assert 0 <= (m.index[0] - (pd.Timestamp("2019-01-01") + pd.DateOffset(years=anos))).days <= 2
        assert ((m.index - pd.DateOffset(years=anos)) - m["inicio"].array).days.max() <= 3


def test_resumo_da_pior_janela_e_vitorias_sobre_o_cdi():
    v = _taxa(0.12)
    v[v.index >= "2022-01-03"] *= 0.8  # queda de 20% num dia
    j = {x["anos"]: x for x in metricas.janelas_moveis({"carteira": v, "CDI": _taxa(0.05)}, _taxa(0.05))}
    assert set(j) == {1, 2, 3}  # 5 anos não cabem
    r = j[1]["resumo"]["carteira"]
    assert r["pior"] == pytest.approx(1.12 * 0.8 - 1, abs=2e-3)
    assert r["pior_inicio"] < "2022-01-03" <= r["pior_fim"]
    # só perdem do CDI as janelas que contêm a queda: ~1 dos 4 anos de datas finais
    assert r["venceu_cdi"] == pytest.approx(0.75, abs=0.01) and r["negativas"] == pytest.approx(0.25, abs=0.01)
    assert j[1]["resumo"]["CDI"]["venceu_cdi"] is None
    assert j[1]["curvas"]["carteira"]["datas"][-1] == "2023-12-29"


def test_periodo_curto_nao_tem_janelas():
    assert metricas.janelas_moveis({"carteira": _taxa(0.1, IDX[:300])}) == []


def test_tempo_abaixo_do_pico():
    idx = pd.to_datetime(["2024-01-01", "2024-01-05", "2024-02-01", "2024-03-01", "2024-03-02", "2024-03-10"])
    r = metricas.tempo_abaixo_do_pico(pd.Series([1, 2, 1.5, 2, 1.9, 1.8], index=idx))
    assert r == {"dias": 56, "inicio": "2024-01-05", "fim": "2024-03-01", "recuperado": True}
    r = metricas.tempo_abaixo_do_pico(pd.Series([1, 3, 2.9, 2, 1.9, 1.8], index=idx))
    assert r["inicio"] == "2024-01-05" and r["fim"] == "2024-03-10" and not r["recuperado"]
    assert metricas.tempo_abaixo_do_pico(_taxa(0.1)) is None  # fim de semana não é queda


def test_inflacao_usa_so_o_trecho_publicado():
    fins = pd.date_range("2020-12-31", "2022-12-31", freq="ME")
    ipca = pd.Series(1.05 ** ((fins - fins[0]).days / 365.25), index=fins)
    d = pd.Timestamp
    # começa no meio do mês e acaba depois do último IPCA publicado: a taxa ao ano não muda
    assert metricas.inflacao_ao_ano(ipca, d("2021-03-15"), d("2023-01-20")) == pytest.approx(0.05)
    assert metricas.inflacao_ao_ano(ipca, d("2022-11-01"), d("2023-06-30")) is None
    assert metricas.inflacao_ao_ano(ipca, d("2019-01-01"), d("2022-06-30")) is None
