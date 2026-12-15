import pytest
from fastapi.testclient import TestClient

import server
from dados import cache

EXEMPLO = {
    "modo": "peso",
    "ativos": [{"ticker": "IB5M11", "peso": 60}, {"ticker": "IVVB11", "peso": 40}],
    "rebalanceamento": "Q",
    "comparativos": ["IBOV", "CDI"],
}


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "_pasta", tmp_path)
    return TestClient(server.app)


def test_ciclo_completo(cliente):
    assert cliente.get("/api/carteiras").json() == []
    r = cliente.post("/api/carteiras", json={"nome": "  Minha   carteira ", "dados": EXEMPLO})
    assert r.status_code == 201
    c = r.json()
    assert c["nome"] == "Minha carteira" and c["dados"]["ativos"][0]["ticker"] == "IB5M11"

    lista = cliente.get("/api/carteiras").json()
    assert [x["nome"] for x in lista] == ["Minha carteira"]

    novo = {**EXEMPLO, "rebalanceamento": "A"}
    r = cliente.put(f"/api/carteiras/{c['id']}", json={"nome": "Renomeada", "dados": novo})
    assert r.status_code == 200 and r.json()["dados"]["rebalanceamento"] == "A"
    assert cliente.get(f"/api/carteiras/{c['id']}").json()["nome"] == "Renomeada"

    assert cliente.delete(f"/api/carteiras/{c['id']}").status_code == 204
    assert cliente.get(f"/api/carteiras/{c['id']}").status_code == 404
    assert cliente.delete(f"/api/carteiras/{c['id']}").status_code == 404


def test_nome_repetido(cliente):
    cliente.post("/api/carteiras", json={"nome": "A", "dados": EXEMPLO})
    r = cliente.post("/api/carteiras", json={"nome": "a", "dados": EXEMPLO})  # sem diferenciar maiúsculas
    assert r.status_code == 409
    b = cliente.post("/api/carteiras", json={"nome": "B", "dados": EXEMPLO}).json()
    assert cliente.put(f"/api/carteiras/{b['id']}", json={"nome": "A", "dados": EXEMPLO}).status_code == 409


def test_validacao(cliente):
    assert cliente.post("/api/carteiras", json={"nome": "", "dados": EXEMPLO}).status_code == 422
    assert cliente.post("/api/carteiras", json={"nome": "X", "dados": {**EXEMPLO, "ativos": []}}).status_code == 422
    assert cliente.post("/api/carteiras", json={"nome": "X", "dados": {**EXEMPLO, "modo": "outro"}}).status_code == 422


def test_exportar_importar(cliente):
    cliente.post("/api/carteiras", json={"nome": "A", "dados": EXEMPLO})
    r = cliente.get("/api/carteiras/exportar")
    assert "attachment" in r.headers["content-disposition"]
    backup = r.json()
    assert backup["formato"] == "backtest-b3-carteiras" and len(backup["carteiras"]) == 1

    r = cliente.post("/api/carteiras/importar", json=backup)
    assert r.json() == {"importadas": 1, "renomeadas": [{"de": "A", "para": "A (2)"}]}
    assert [x["nome"] for x in cliente.get("/api/carteiras").json()] == ["A", "A (2)"]


def test_arquivo_separado_do_cache(cliente, tmp_path):
    cliente.post("/api/carteiras", json={"nome": "A", "dados": EXEMPLO})
    assert (tmp_path / "carteiras.sqlite").exists()
    (tmp_path / "cache.sqlite").unlink(missing_ok=True)
    assert len(cliente.get("/api/carteiras").json()) == 1
