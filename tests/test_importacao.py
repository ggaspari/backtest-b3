import datetime as dt
import io

import openpyxl
import pytest
from fastapi.testclient import TestClient

import server
import pandas as pd

from dados import cache, fontes, importacao


def _datas(n=40, inicio=dt.date(2024, 1, 2)):
    d, saida = inicio, []
    while len(saida) < n:
        if d.weekday() < 5:
            saida.append(d)
        d += dt.timedelta(days=1)
    return saida


def _csv_br(n=40):
    br = lambda x: f"{x:.2f}".replace(".", ",")
    linhas = ["Data;Abertura;Fechamento;Volume"]
    for i, d in enumerate(_datas(n)):
        linhas.append(f"{d:%d/%m/%Y};{br(10 + i * 0.1)};{br(10.5 + i * 0.1)};1.234.567")
    return "\n".join(linhas).encode("latin-1")


def _xlsx_itnow(n=40):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["It Now IMA-B 5 P2 - HISTÓRICO DE COTAS"])
    ws.append(["Data", "Patrimônio Líquido (R$)", "Cota (R$)", "Cotação do Fundo em Bolsa", None, "Ágio (%)"])
    ws.append([None, "Médio", "Fechamento", "Médio", "Fechamento", "Fechamento"])
    ws.append([None] * 6)
    for i, d in enumerate(reversed(_datas(n))):  # a It Now lista do mais recente para o mais antigo
        ws.append([dt.datetime(d.year, d.month, d.day), 4.9e9, 116.9 - i * 0.1, 117.0 - i * 0.1, 117.02 - i * 0.1, 0.0012])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_csv_brasileiro_sugere_fechamento():
    a = importacao.analisar(importacao.ler_linhas(_csv_br(), "x.csv"))
    sugerida = next(c for c in a["colunas"] if c["indice"] == a["sugerida"])
    assert sugerida["nome"] == "Fechamento" and a["linhas"] == 40
    assert sugerida["primeiro"]["valor"] == pytest.approx(10.5)
    assert "Volume" in {c["nome"] for c in a["colunas"]}  # é numérica, mas não é a sugerida


def test_csv_em_ingles_com_close():
    linhas = ["Date,Open,Close,Adj Close,Volume"] + [
        f"{d:%Y-%m-%d},{10 + i:.2f},{11 + i:.2f},{11.5 + i:.2f},1000" for i, d in enumerate(_datas())]
    a = importacao.analisar(importacao.ler_linhas("\n".join(linhas).encode(), "y.csv"))
    nome = next(c["nome"] for c in a["colunas"] if c["indice"] == a["sugerida"])
    assert nome in ("Close", "Adj Close")


def test_xlsx_com_cabecalho_em_duas_linhas():
    linhas = importacao.ler_linhas(_xlsx_itnow(), "historico.xlsx")
    a = importacao.analisar(linhas)
    nomes = {c["indice"]: c["nome"] for c in a["colunas"]}
    assert nomes[a["sugerida"]] == "Cotação do Fundo em Bolsa · Fechamento"
    s = importacao.extrair(linhas, a, a["sugerida"])
    assert s.index.is_monotonic_increasing and len(s) == 40
    assert s.iloc[-1] == pytest.approx(117.02)


def test_numeros_em_varios_formatos():
    assert importacao._numero("1.234,56") == pytest.approx(1234.56)
    assert importacao._numero("1,234.56") == pytest.approx(1234.56)
    assert importacao._numero("117,02") == pytest.approx(117.02)
    assert importacao._numero("117.02") == pytest.approx(117.02)
    assert importacao._numero("R$ 1.234.567") == pytest.approx(1234567)
    assert importacao._numero("abc") is None


def test_arquivos_invalidos():
    with pytest.raises(importacao.ArquivoInvalido):
        importacao.analisar(importacao.ler_linhas(b"Data;Preco\n01/01/2024;10\n", "pouco.csv"))
    with pytest.raises(importacao.ArquivoInvalido):
        importacao.ler_linhas(b"PK\x03\x04lixo", "quebrado.xlsx")


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "_pasta", tmp_path)

    def sem_yahoo(simbolo):
        raise fontes.TickerSemDados(simbolo)

    monkeypatch.setattr(fontes.yahoo, "baixar", sem_yahoo)  # sem rede nos testes
    return TestClient(server.app)


def test_fluxo_completo_pela_api(cliente):
    r = cliente.post("/api/importacao/analisar?nome=historico.xlsx", content=_xlsx_itnow(60),
                     headers={"Content-Type": "application/octet-stream"})
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["linhas"] == 60 and "_col_data" not in a
    c = cliente.post("/api/importacao/confirmar", json={"token": a["token"], "ticker": "b5p211", "coluna": a["sugerida"]})
    assert c.status_code == 200, c.text
    info = c.json()
    assert info["ticker"] == "B5P211" and info["coluna"] == "Cotação do Fundo em Bolsa · Fechamento" and info["pontos"] == 60

    v = cliente.get("/api/validar?ticker=B5P211").json()
    assert v["ok"] and v["importado"]["arquivo"] == "historico.xlsx"
    assert [i["ticker"] for i in cliente.get("/api/importados").json()] == ["B5P211"]

    d = cliente.post("/api/backtest", json={"ativos": [{"ticker": "B5P211", "peso": 100}]}).json()
    assert any("dados importados" in aviso for aviso in d["avisos"])
    assert d["series"][0]["valores"][-1] == pytest.approx(100 * 117.02 / (117.02 - 5.9))

    assert cliente.delete("/api/importados/B5P211").status_code == 204
    assert cliente.delete("/api/importados/B5P211").status_code == 404
    assert cliente.get("/api/importados").json() == []


def test_erros_da_api(cliente):
    r = cliente.post("/api/importacao/analisar?nome=x.csv", content=b"nada aqui",
                     headers={"Content-Type": "application/octet-stream"})
    assert r.status_code == 422
    r = cliente.post("/api/importacao/confirmar", json={"token": "inexistente", "ticker": "X", "coluna": 1})
    assert r.status_code == 422 and "expirou" in r.json()["detail"]


def test_depois_do_arquivo_segue_com_yahoo(cliente, monkeypatch):
    datas = [pd.Timestamp(d) for d in _datas(80)]
    # Yahoo com defeito no período do arquivo (preço parado em 71,25) e variações reais depois
    yh = pd.Series([71.25] * 60 + [71.25 * (1.01 ** (i + 1)) for i in range(20)], index=datas)
    monkeypatch.setattr(fontes.yahoo, "baixar", lambda simbolo: yh)
    a = cliente.post("/api/importacao/analisar?nome=historico.xlsx", content=_xlsx_itnow(60),
                     headers={"Content-Type": "application/octet-stream"}).json()
    cliente.post("/api/importacao/confirmar", json={"token": a["token"], "ticker": "B5P211", "coluna": a["sugerida"]})

    s = fontes.preco("B5P211")
    assert len(s) == 80 and s.index.is_monotonic_increasing
    assert s.iloc[59] == pytest.approx(117.02)  # último preço do arquivo
    assert s.iloc[-1] == pytest.approx(117.02 * 1.01 ** 20)  # encadeado nas variações do Yahoo

    d = cliente.post("/api/backtest", json={"ativos": [{"ticker": "B5P211", "peso": 100}]}).json()
    assert any("segue com as variações diárias do Yahoo" in aviso for aviso in d["avisos"])
