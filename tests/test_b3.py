import pandas as pd
import pytest

from dados import b3, cache, fontes

RESPOSTA = {
    "results": [
        {"day": 1, "rateValue1": None, "rateValue2": "3.320,47", **{f"rateValue{m}": None for m in range(3, 13)}},
        {"day": 2, "rateValue1": "3.314,09", "rateValue2": "3.321,00", **{f"rateValue{m}": None for m in range(3, 13)}},
        {"day": 30, "rateValue1": "3.340,16", "rateValue2": "9.999,99", **{f"rateValue{m}": None for m in range(3, 13)}},
    ]
}


def test_interpretar_tabela_dia_x_mes():
    s = b3.interpretar(2024, RESPOSTA)
    assert s.loc["2024-01-02"] == pytest.approx(3314.09)
    assert s.loc["2024-02-01"] == pytest.approx(3320.47)
    assert s.loc["2024-01-30"] == pytest.approx(3340.16)
    # 30/02 não existe: ignorado
    assert pd.Timestamp("2024-03-01") not in s.index and len(s) == 4
    assert s.index.is_monotonic_increasing


@pytest.fixture
def cache_temp(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "_pasta", tmp_path)


def test_anos_fechados_nao_sao_baixados_de_novo(cache_temp, monkeypatch):
    chamadas = []

    def falso(cli, indice, ano):
        chamadas.append(ano)
        return pd.Series(range(10), index=pd.date_range(f"{ano}-03-01", periods=10, freq="B"), dtype=float)

    monkeypatch.setattr(b3, "_baixar_ano", falso)
    monkeypatch.setitem(b3.PRIMEIRO_ANO, "IFIX", pd.Timestamp.today().year - 2)
    s = b3.indice("IFIX")
    assert len(chamadas) == 3 and len(s) == 30
    chamadas.clear()
    b3.indice("IFIX")
    assert chamadas == []  # tudo em cache (ano corrente ainda dentro da validade)


def test_falha_em_ano_fechado_derruba_a_serie(cache_temp, monkeypatch):
    def falso(cli, indice, ano):
        raise b3.FalhaB3("fora do ar")
    monkeypatch.setattr(b3, "_baixar_ano", falso)
    with pytest.raises(b3.FalhaB3):
        b3.indice("IDIV")


def test_comparativo_cai_na_reserva(cache_temp, monkeypatch):
    def b3_fora(indice):
        raise b3.FalhaB3("fora do ar")
    etf = pd.Series([10.0, 11.0], index=pd.to_datetime(["2024-01-02", "2024-01-03"]))
    monkeypatch.setattr(b3, "indice", b3_fora)
    monkeypatch.setitem(fontes.RESERVAS, "IFIX", ("IFIX ≈ XFIX11", lambda: etf))
    serie, nome, aprox, aviso = fontes.comparativo("IFIX")
    assert nome == "IFIX ≈ XFIX11" and aprox is True and "XFIX11" in aviso
    assert serie.tolist() == [10.0, 11.0]


def test_comparativo_oficial(cache_temp, monkeypatch):
    oficial = pd.Series([3000.0, 3010.0], index=pd.to_datetime(["2024-01-02", "2024-01-03"]))
    monkeypatch.setattr(b3, "indice", lambda i: oficial)
    serie, nome, aprox, aviso = fontes.comparativo("IFIX")
    assert (nome, aprox, aviso) == ("IFIX", False, None)


def test_cache_antigo_do_etf_nao_e_usado_como_oficial(cache_temp, monkeypatch):
    # até a v8 o ETF ficava em "cmp:IFIX"; não pode aparecer como índice oficial
    etf = pd.Series([10.0, 11.0], index=pd.to_datetime(["2024-01-02", "2024-01-03"]))
    cache.gravar("cmp:IFIX", etf)
    oficial = pd.Series([3000.0, 3010.0], index=pd.to_datetime(["2024-01-02", "2024-01-03"]))
    monkeypatch.setattr(b3, "indice", lambda i: oficial)
    serie, nome, _, _ = fontes.comparativo("IFIX")
    assert serie.tolist() == [3000.0, 3010.0] and nome == "IFIX"


def test_pre_aquecer_tenta_de_novo_o_que_falhou(cache_temp, monkeypatch):
    tentativas = {"IFIX": 0, "IDIV": 0, "SMLL": 0}
    serie = pd.Series(range(30), index=pd.date_range("2024-01-02", periods=30, freq="B"), dtype=float)

    def falso(indice):
        tentativas[indice] += 1
        if indice == "SMLL" and tentativas[indice] == 1:
            raise b3.FalhaB3("passageira")
        return serie

    monkeypatch.setattr(b3, "indice", falso)
    fontes.pre_aquecer(rodadas=3, intervalo=0)
    assert tentativas == {"IFIX": 1, "IDIV": 1, "SMLL": 2}
