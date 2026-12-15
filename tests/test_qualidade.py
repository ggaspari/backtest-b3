import numpy as np
import pandas as pd

import qualidade


def _serie(valores):
    return pd.Series(valores, index=pd.date_range("2022-01-03", periods=len(valores), freq="B"), dtype=float)


def test_serie_normal_sem_problemas():
    rng = np.random.default_rng(1)
    s = _serie(100 * np.cumprod(1 + rng.normal(0, 0.01, 500)))
    assert qualidade.problemas(s) == []


def test_preco_congelado_e_salto():
    s = _serie([70 + i * 0.1 for i in range(20)] + [71.25] * 30 + [101.9, 102.0])
    achados = qualidade.problemas(s)
    assert any("congelado em 71.25 por 30 pregões" in a for a in achados)
    assert any("+43%" in a for a in achados)


def test_trecho_curto_parado_nao_alerta():
    s = _serie([10 + i * 0.1 for i in range(20)] + [12] * 6 + [12.1, 12.2])
    assert qualidade.problemas(s) == []


def test_janela_ignora_problema_fora_dela():
    s = _serie([71.25] * 30 + [71.3 + i * 0.1 for i in range(30)])
    assert qualidade.problemas(s) != []
    assert qualidade.problemas(s, inicio=s.index[35]) == []
