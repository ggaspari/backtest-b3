import sys

import desktop
from dados import yahoo


def test_dados_ficam_na_pasta_do_usuario(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("DATA_DIR", raising=False)
    assert desktop.preparar_ambiente() == tmp_path / "BacktestB3"
    assert (tmp_path / "BacktestB3").is_dir()


def test_porta_alternativa_quando_a_preferida_esta_ocupada():
    import socket
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", desktop.PORTA_PREFERIDA))
        except OSError:
            pass  # já ocupada por outro programa: serve do mesmo jeito
        assert desktop.escolher_porta() not in (0, desktop.PORTA_PREFERIDA)


def test_worker_no_executavel_chama_o_proprio_programa(monkeypatch):
    assert yahoo._comando_worker("PETR4.SA")[1:3] == ["-m", "dados.yahoo_worker"]
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert yahoo._comando_worker("PETR4.SA") == [sys.executable, "--yahoo-worker", "PETR4.SA"]


def test_worker_com_erro_devolve_codigo_e_nao_levanta(monkeypatch, capsys):
    import dados.yahoo_worker

    def falha(s):
        raise RuntimeError("sem rede")

    monkeypatch.setattr(dados.yahoo_worker, "main", falha)
    assert desktop.rodar_worker("X") == 1 and "sem rede" in capsys.readouterr().err
