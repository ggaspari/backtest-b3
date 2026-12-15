import json
import subprocess

import pytest

from dados import yahoo


class _Resultado:
    def __init__(self, returncode, stdout="", stderr=""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


def test_tempo_esgotado_vira_falha(monkeypatch):
    def lento(*a, **k):
        raise subprocess.TimeoutExpired(a[0], k["timeout"])
    monkeypatch.setattr(yahoo.subprocess, "run", lento)
    with pytest.raises(yahoo.FalhaYahoo, match="não respondeu"):
        yahoo.baixar("PETR4.SA")


def test_sem_dados(monkeypatch):
    monkeypatch.setattr(yahoo.subprocess, "run", lambda *a, **k: _Resultado(3))
    with pytest.raises(yahoo.TickerSemDados):
        yahoo.baixar("XXXX3.SA")


def test_erro_do_worker(monkeypatch):
    monkeypatch.setattr(yahoo.subprocess, "run", lambda *a, **k: _Resultado(1, stderr="Traceback\nConnectionError: boom"))
    with pytest.raises(yahoo.FalhaYahoo, match="boom"):
        yahoo.baixar("PETR4.SA")


def test_sucesso(monkeypatch):
    saida = json.dumps({"d": ["2024-01-02", "2024-01-03"], "v": [10.0, 11.0]})
    monkeypatch.setattr(yahoo.subprocess, "run", lambda *a, **k: _Resultado(0, stdout=saida))
    s = yahoo.baixar("PETR4.SA")
    assert s.tolist() == [10.0, 11.0] and str(s.index[0].date()) == "2024-01-02"
