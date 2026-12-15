"""Motor do backtest: alinhamento de séries, janela e simulação da carteira."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

REBALANCEAMENTOS = {
    "nenhum": "Comprar e segurar",
    "M": "Mensal",
    "Q": "Trimestral",
    "S": "Semestral",
    "A": "Anual",
}


@dataclass
class Janela:
    inicio: pd.Timestamp
    fim: pd.Timestamp
    limitante_inicio: str
    limitante_fim: str


def calcular_janela(series: dict[str, pd.Series]) -> Janela:
    """Janela máxima em que todos os ativos têm cotação."""
    if not series:
        raise ValueError("nenhum ativo informado")
    primeiras = {t: s.index.min() for t, s in series.items()}
    ultimas = {t: s.index.max() for t, s in series.items()}
    lim_ini = max(primeiras, key=primeiras.get)
    lim_fim = min(ultimas, key=ultimas.get)
    if primeiras[lim_ini] >= ultimas[lim_fim]:
        raise ValueError(
            f"os ativos não têm período em comum ({lim_ini} começa depois que {lim_fim} termina)"
        )
    return Janela(primeiras[lim_ini], ultimas[lim_fim], lim_ini, lim_fim)


def alinhar(series: dict[str, pd.Series], inicio, fim) -> pd.DataFrame:
    """Une os preços no calendário de pregões (união das datas) e preenche lacunas
    com o último preço conhecido."""
    df = pd.concat(series, axis=1).sort_index().ffill()
    df = df.loc[inicio:fim].dropna()
    if len(df) < 2:
        raise ValueError("período curto demais para simular")
    return df


def pesos_de_valores(valores: dict[str, float]) -> tuple[dict[str, float], float]:
    """Converte aportes em R$ por ativo em pesos (somando 1) e valor total."""
    total = float(sum(valores.values()))
    if total <= 0:
        raise ValueError("o aporte total precisa ser maior que zero")
    if any(v < 0 for v in valores.values()):
        raise ValueError("aportes não podem ser negativos")
    return {t: v / total for t, v in valores.items()}, total


def _pontos_rebalanceamento(idx: pd.DatetimeIndex, freq: str) -> list[pd.Timestamp]:
    """Último pregão de cada período (exceto o último período), mais o primeiro dia."""
    if freq == "nenhum":
        return [idx[0]]
    if freq == "M":
        chave = idx.year * 12 + idx.month
    elif freq == "Q":
        chave = idx.year * 4 + (idx.month - 1) // 3
    elif freq == "S":
        chave = idx.year * 2 + (idx.month - 1) // 6
    elif freq == "A":
        chave = idx.year
    else:
        raise ValueError(f"rebalanceamento inválido: {freq}")
    s = pd.Series(idx, index=idx)
    fins = s.groupby(chave).max().tolist()[:-1]
    return sorted({idx[0], *fins})


def simular(
    precos: pd.DataFrame, pesos: dict[str, float], valor_inicial: float, freq: str = "nenhum"
) -> tuple[pd.Series, dict[str, float]]:
    """Valor diário da carteira e pesos ao final do período.

    Frações de ação são permitidas (carteira teórica) e os proventos já estão
    no preço ajustado, ou seja, são reinvestidos no próprio ativo.
    """
    w = pd.Series(pesos, dtype=float)
    if abs(w.sum() - 1) > 1e-6:
        raise ValueError("os pesos precisam somar 100%")
    precos = precos[w.index]
    pontos = _pontos_rebalanceamento(precos.index, freq)
    pontos.append(precos.index[-1])

    v = float(valor_inicial)
    trechos = []
    quantidades = None
    for ini, fim in zip(pontos[:-1], pontos[1:]):
        bloco = precos.loc[ini:fim]
        quantidades = v * w / bloco.iloc[0]
        valores = bloco.mul(quantidades, axis=1).sum(axis=1)
        trechos.append(valores if not trechos else valores.iloc[1:])
        v = float(valores.iloc[-1])

    serie = pd.concat(trechos)
    finais = quantidades * precos.iloc[-1]
    pesos_finais = (finais / finais.sum()).to_dict()
    return serie, pesos_finais
