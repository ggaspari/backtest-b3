"""Motor do backtest: alinhamento de séries, janela e simulação da carteira."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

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


DISTANCIA_EMENDA = 10  # dias, no máximo, entre a ponta de uma série e a data usada na emenda


def emendar_antes(serie: pd.Series, outra: pd.Series) -> pd.Series:
    """Prolonga `serie` para trás com as variações de `outra`, encadeadas na primeira data que as
    duas têm. Sem data em comum perto do início (ou se `outra` não começa antes), devolve `serie`."""
    ini = serie.index[0]
    comuns = serie.index.intersection(outra.index)
    if comuns.empty or (comuns[0] - ini).days > DISTANCIA_EMENDA:
        return serie
    antes = outra[outra.index < ini] / outra[comuns[0]] * serie[comuns[0]]
    return pd.concat([antes, serie]) if len(antes) else serie


def ancorar_fim_de_mes(indice: pd.Series, pregoes: pd.DatetimeIndex) -> pd.Series:
    """Traz cada ponto de fim de mês (IPCA) para o último pregão daquele mês.

    Sem isso, quando o mês termina em dia sem pregão (fim de semana, 31/12), a variação só
    apareceria no mês seguinte. Se as datas acabam no meio do mês, o ponto não é adiantado."""
    novas = []
    for d in indice.index:
        i = pregoes.searchsorted(d, side="right") - 1
        p = pregoes[i] if i >= 0 else None
        mesmo_mes = p is not None and (p.year, p.month) == (d.year, d.month)
        mes_completo = i + 1 < len(pregoes) or (mesmo_mes and (d - p).days <= 5)
        novas.append(p if mesmo_mes and mes_completo else d)
    return pd.Series(indice.to_numpy(), index=pd.DatetimeIndex(novas))


def pesos_de_valores(valores: dict[str, float]) -> tuple[dict[str, float], float]:
    """Converte aportes em R$ por ativo em pesos (somando 1) e valor total."""
    total = float(sum(valores.values()))
    if total <= 0:
        raise ValueError("o aporte total precisa ser maior que zero")
    if any(v < 0 for v in valores.values()):
        raise ValueError("aportes não podem ser negativos")
    return {t: v / total for t, v in valores.items()}, total


def _chave_periodo(idx: pd.DatetimeIndex, freq: str):
    if freq == "M":
        return idx.year * 12 + idx.month
    if freq == "Q":
        return idx.year * 4 + (idx.month - 1) // 3
    if freq == "S":
        return idx.year * 2 + (idx.month - 1) // 6
    if freq == "A":
        return idx.year
    raise ValueError(f"frequência inválida: {freq}")


def _pontos_rebalanceamento(idx: pd.DatetimeIndex, freq: str) -> list[pd.Timestamp]:
    """Último pregão de cada período (exceto o último período), mais o primeiro dia."""
    if freq == "nenhum":
        return [idx[0]]
    s = pd.Series(idx, index=idx)
    fins = s.groupby(_chave_periodo(idx, freq)).max().tolist()[:-1]
    return sorted({idx[0], *fins})


def datas_de_aporte(idx: pd.DatetimeIndex, freq: str) -> list[pd.Timestamp]:
    """Primeiro pregão de cada período, a partir do período seguinte ao do início."""
    s = pd.Series(idx, index=idx)
    inicios = s.groupby(_chave_periodo(idx, freq)).min().tolist()
    # o período do início já começa em idx[0]; os aportes vêm dos períodos seguintes
    return [d for d in inicios if d > idx[0]]


@dataclass
class Simulacao:
    valor: pd.Series        # patrimônio diário (R$), já com os aportes
    cotas: pd.Series        # valor da cota, começando em valor_inicial (não é afetado pelos aportes)
    aportado: pd.Series     # total aportado acumulado (inclui o valor inicial)
    fluxos: list            # [(data, valor)] dos aportes (sem o inicial)
    pesos_finais: dict
    ganhos: pd.DataFrame    # R$ que cada ativo ganhou ou perdeu em cada dia (soma = variação sem os aportes)
    pesos_medios: dict      # média dos pesos no início de cada dia


def simular_completo(
    precos: pd.DataFrame, pesos: dict[str, float], valor_inicial: float, freq: str = "nenhum",
    aporte: float = 0.0, freq_aporte: str = "M",
) -> Simulacao:
    """Simula a carteira dia a dia.

    - Rebalanceamento no fechamento do último pregão de cada período (`freq`).
    - Aporte fixo no primeiro pregão de cada período (`freq_aporte`), a partir do
      período seguinte ao início, distribuído só entre os ativos abaixo do peso-alvo,
      proporcionalmente ao que falta a cada um.
    - Frações de ação são permitidas e os proventos já estão no preço ajustado.
    - A cota mede a estratégia sem o efeito dos aportes (como fundos medem rentabilidade).
    """
    w = pd.Series(pesos, dtype=float)
    if abs(w.sum() - 1) > 1e-6:
        raise ValueError("os pesos precisam somar 100%")
    precos = precos[w.index]
    idx = precos.index
    P = precos.to_numpy(dtype=float)
    alvo = w.to_numpy()
    rebal = set(_pontos_rebalanceamento(idx, freq)) - {idx[0]}
    aportes = set(datas_de_aporte(idx, freq_aporte)) if aporte and aporte > 0 else set()

    q = float(valor_inicial) * alvo / P[0]
    n = len(idx)
    valor = np.empty(n)
    cotas = np.empty(n)
    aportado = np.empty(n)
    ganhos = np.zeros((n, len(alvo)))
    soma_pesos = np.zeros(len(alvo))
    fluxos = []
    total_aportado = float(valor_inicial)
    valor[0] = cotas[0] = float(valor_inicial)
    aportado[0] = total_aportado
    for t in range(1, n):
        ganhos[t] = q * (P[t] - P[t - 1])
        soma_pesos += q * P[t - 1] / valor[t - 1]
        antes = float(q @ P[t])                  # patrimônio antes de qualquer fluxo do dia
        cotas[t] = cotas[t - 1] * antes / valor[t - 1]
        depois = antes
        if idx[t] in aportes:
            atuais = q * P[t]
            falta = np.maximum(alvo * (antes + aporte) - atuais, 0.0)
            distribuicao = aporte * (falta / falta.sum() if falta.sum() > 0 else alvo)
            q = q + distribuicao / P[t]
            depois = antes + aporte
            total_aportado += aporte
            fluxos.append((idx[t], float(aporte)))
        if idx[t] in rebal:
            q = depois * alvo / P[t]
        valor[t] = depois
        aportado[t] = total_aportado

    finais = q * P[-1]
    return Simulacao(
        valor=pd.Series(valor, index=idx),
        cotas=pd.Series(cotas, index=idx),
        aportado=pd.Series(aportado, index=idx),
        fluxos=fluxos,
        pesos_finais=dict(zip(w.index, finais / finais.sum())),
        ganhos=pd.DataFrame(ganhos, index=idx, columns=w.index),
        pesos_medios=dict(zip(w.index, soma_pesos / (n - 1))),
    )


def simular(
    precos: pd.DataFrame, pesos: dict[str, float], valor_inicial: float, freq: str = "nenhum"
) -> tuple[pd.Series, dict[str, float]]:
    """Valor diário da carteira (sem aportes) e pesos ao final do período."""
    r = simular_completo(precos, pesos, valor_inicial, freq)
    return r.valor, r.pesos_finais


def aplicar_fluxos(indice: pd.Series, valor_inicial: float, fluxos: list) -> pd.Series:
    """Patrimônio de quem investe tudo num índice, com os mesmos aportes nas mesmas datas
    (para comparar a carteira com 'e se eu tivesse aportado no CDI/Ibovespa')."""
    datas = dict(fluxos)
    unidades = valor_inicial / float(indice.iloc[0])
    valores = []
    for d, nivel in indice.items():
        if d in datas and d != indice.index[0]:
            unidades += datas[d] / float(nivel)
        valores.append(unidades * float(nivel))
    return pd.Series(valores, index=indice.index)
