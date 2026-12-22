"""Métricas de risco e retorno sobre uma série de valores diários."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

PREGOES_ANO = 252


def calcular(valores: pd.Series, indice_rf: pd.Series | None = None) -> dict:
    valores = valores.dropna()
    ini, fim = valores.index[0], valores.index[-1]
    anos = (fim - ini).days / 365.25
    total = valores.iloc[-1] / valores.iloc[0] - 1
    cagr = (1 + total) ** (1 / anos) - 1 if anos > 0 else math.nan

    ret = valores.pct_change().dropna()
    vol = float(ret.std(ddof=1) * math.sqrt(PREGOES_ANO)) if len(ret) > 1 else math.nan

    sharpe = math.nan
    if indice_rf is not None and vol and vol > 1e-4:
        rf = indice_rf.reindex(valores.index).ffill().pct_change().reindex(ret.index).fillna(0)
        excesso = ret - rf
        sharpe = float(excesso.mean() * PREGOES_ANO / vol)

    pico = valores.cummax()
    dd = valores / pico - 1
    max_dd = float(dd.min())
    data_fundo = dd.idxmin()

    return {
        "inicio": ini.strftime("%Y-%m-%d"),
        "fim": fim.strftime("%Y-%m-%d"),
        "valor_final": float(valores.iloc[-1]),
        "retorno_total": float(total),
        "cagr": _limpo(cagr),
        "volatilidade": _limpo(vol),
        "sharpe": _limpo(sharpe),
        "max_drawdown": max_dd,
        "data_fundo": data_fundo.strftime("%Y-%m-%d"),
    }


def _limpo(x):
    return None if x is None or not np.isfinite(x) else float(x)


def retornos_mensais(valores: pd.Series) -> list[dict]:
    """Retorno de cada mês e de cada ano.

    O primeiro mês (e o primeiro ano) é parcial: conta a partir do primeiro dia da série.
    Retorna [{"ano": 2024, "meses": [12 valores ou None], "total": float}, ...].
    """
    v = valores.dropna()
    if len(v) < 2:
        return []
    fim_mes = v.groupby([v.index.year, v.index.month]).last()
    base = pd.concat([pd.Series([v.iloc[0]]), fim_mes.reset_index(drop=True)]).reset_index(drop=True)
    rets = (base.iloc[1:].values / base.iloc[:-1].values) - 1
    linhas: dict[int, dict] = {}
    for (ano, mes), r in zip(fim_mes.index, rets):
        linha = linhas.setdefault(ano, {"ano": int(ano), "meses": [None] * 12})
        linha["meses"][mes - 1] = float(r)
    fim_ano = v.groupby(v.index.year).last()
    anterior = v.iloc[0]
    for ano, ultimo in fim_ano.items():
        linhas[ano]["total"] = float(ultimo / anterior - 1)
        anterior = ultimo
    return [linhas[a] for a in sorted(linhas)]


def correlacao(series: dict[str, pd.Series], minimo: int = 60) -> dict:
    """Matriz de correlação dos retornos diários (pares calculados nas datas em comum).

    Pares com menos de `minimo` retornos em comum ficam como None.
    """
    rets = pd.DataFrame({k: v.pct_change() for k, v in series.items()}).iloc[1:]
    m = rets.corr(min_periods=minimo)
    nomes = list(series)
    return {
        "nomes": nomes,
        "matriz": [[_limpo(m.loc[a, b]) for b in nomes] for a in nomes],
        "dias": int(rets.dropna(how="all").shape[0]),
    }


def aderencia(serie: pd.Series, outra: pd.Series, minimo: int = 60) -> dict | None:
    """Quanto `outra` acompanhou `serie` no período em comum: correlação dos retornos diários e
    diferença de retorno ao ano (positiva = `serie` rendeu mais)."""
    df = pd.concat([serie, outra], axis=1, join="inner").dropna()
    if len(df) <= minimo:
        return None
    anos = (df.index[-1] - df.index[0]).days / 365.25
    aa = (df.iloc[-1] / df.iloc[0]) ** (1 / anos) - 1
    rets = df.pct_change().iloc[1:]
    return {"correlacao": _limpo(rets.iloc[:, 0].corr(rets.iloc[:, 1])),
            "diferenca_ao_ano": float(aa.iloc[0] - aa.iloc[1]), "anos": round(anos, 1)}


def contribuicoes(ganhos: pd.DataFrame, patrimonio: pd.Series, cotas: pd.Series) -> dict[str, dict]:
    """Quanto cada ativo trouxe de retorno e de risco para a carteira.

    - `retorno`: parte do retorno total por cotas; a soma dos ativos é o retorno total da carteira.
    - `ganho`: em R$, inclusive sobre os aportes; a soma é o lucro.
    - `risco`: covariância do ativo com a carteira ÷ variância da carteira; soma 1. Negativa quando
      o ativo costuma compensar os demais. None se a carteira não varia.
    """
    diarios = ganhos.iloc[1:].div(patrimonio.shift(1).iloc[1:], axis=0)  # soma por dia = retorno do dia
    retorno = diarios.mul(cotas.shift(1).iloc[1:], axis=0).sum() / cotas.iloc[0]
    total = diarios.sum(axis=1)
    var = float(total.var()) if len(total) > 1 else 0.0
    return {t: {"retorno": float(retorno[t]), "ganho": float(ganhos[t].sum()),
                "risco": float(diarios[t].cov(total) / var) if var > 1e-14 else None}
            for t in ganhos.columns}


def tir(entradas: list[tuple[pd.Timestamp, float]], data_final: pd.Timestamp, valor_final: float) -> float | None:
    """Taxa interna de retorno anual (como a XIRR do Excel).

    `entradas`: dinheiro colocado na carteira (valor inicial e aportes), em datas.
    `valor_final`: patrimônio resgatado em `data_final`.
    """
    if not entradas or valor_final <= 0:
        return None
    d0 = min(d for d, _ in entradas)
    fluxos = [((d - d0).days / 365.25, -v) for d, v in entradas] + [((data_final - d0).days / 365.25, valor_final)]

    def vpl(r):
        return sum(v / (1 + r) ** t for t, v in fluxos)

    baixo, alto = -0.9999, 100.0
    if vpl(baixo) * vpl(alto) > 0:
        return None
    for _ in range(200):  # bisseção: o VPL cai com a taxa (saídas antes, entrada no fim)
        meio = (baixo + alto) / 2
        if vpl(meio) > 0:
            baixo = meio
        else:
            alto = meio
        if alto - baixo < 1e-10:
            break
    return (baixo + alto) / 2


# ---------------------------------------------------------------- inflação
def inflacao_ao_ano(ipca: pd.Series, inicio: pd.Timestamp, fim: pd.Timestamp) -> float | None:
    """Inflação média ao ano entre as datas, com o índice interpolado por dia dentro de cada mês.

    O IPCA sai com semanas de atraso: a média usa o trecho já publicado, o que equivale a supor
    que as semanas que faltam seguiram a média do período. Sem ao menos 180 dias publicados, None.
    """
    ipca = ipca.dropna()
    if ipca.empty or inicio < ipca.index[0]:
        return None
    ate = min(fim, ipca.index[-1])
    dias = (ate - inicio).days
    if dias < 180:
        return None
    x = (ipca.index - ipca.index[0]).days.to_numpy()
    nivel = np.interp([(d - ipca.index[0]).days for d in (inicio, ate)], x, np.log(ipca.to_numpy()))
    return float(np.exp((nivel[1] - nivel[0]) * 365.25 / dias) - 1)


# ---------------------------------------------------------------- tempo abaixo do pico
def tempo_abaixo_do_pico(valores: pd.Series) -> dict | None:
    """Trecho mais longo entre um pico e a volta a ele, em dias corridos.

    Se o pico ainda não foi recuperado no fim da série, conta até a última data (recuperado=False).
    None se a série nunca caiu.
    """
    v = valores.dropna()
    no_pico = (v >= v.cummax() * (1 - 1e-9)).to_numpy()
    posicoes = np.flatnonzero(no_pico)
    trechos = [(v.index[a], v.index[b], True) for a, b in zip(posicoes[:-1], posicoes[1:]) if b - a > 1]
    if not no_pico[-1]:
        trechos.append((v.index[posicoes[-1]], v.index[-1], False))
    if not trechos:
        return None
    ini, fim, recuperado = max(trechos, key=lambda t: t[1] - t[0])
    return {"dias": int((fim - ini).days), "inicio": ini.strftime("%Y-%m-%d"),
            "fim": fim.strftime("%Y-%m-%d"), "recuperado": recuperado}


# ---------------------------------------------------------------- janelas móveis
ANOS_JANELAS = (1, 2, 3, 5)
MIN_JANELAS = 126  # ~6 meses de datas finais; com menos, o resumo seria quase uma janela só


def retornos_moveis(valores: pd.Series, anos: int) -> pd.DataFrame:
    """Retorno ao ano de quem ficou exatamente `anos` anos, para cada data final possível.

    Índice: data final. Colunas: "inicio" (último pregão até `anos` anos antes) e "retorno"."""
    v = valores.dropna()
    pos = v.index.searchsorted(v.index - pd.DateOffset(years=anos), side="right") - 1
    ok = pos >= 0
    x = v.to_numpy()
    ret = (x[ok] / x[pos[ok]]) ** (1 / anos) - 1
    return pd.DataFrame({"inicio": v.index[pos[ok]], "retorno": ret}, index=v.index[ok])


def janelas_moveis(curvas: dict[str, pd.Series], cdi: pd.Series | None = None) -> list[dict]:
    """Resumo e curva dos retornos móveis de cada série, para cada tamanho de janela que couber.

    O resumo usa todas as datas finais; a curva, para o gráfico, um ponto a cada 5 pregões."""
    saida = []
    for anos in ANOS_JANELAS:
        resumo, pontos = {}, {}
        for id_, serie in curvas.items():
            m = retornos_moveis(serie, anos)
            if len(m) < MIN_JANELAS:
                continue
            r = m["retorno"]
            venceu = None
            if cdi is not None and id_ != "CDI":
                alinhado = cdi.reindex(cdi.index.union(serie.index)).ffill().reindex(serie.index)
                rf = retornos_moveis(alinhado, anos)["retorno"].reindex(r.index).dropna()
                if len(rf) == len(r):
                    venceu = float((r > rf).mean())
            pior, melhor = r.idxmin(), r.idxmax()
            resumo[id_] = {
                "janelas": int(len(r)),
                "pior": float(r[pior]), "mediana": float(r.median()), "melhor": float(r[melhor]),
                "pior_inicio": m["inicio"][pior].strftime("%Y-%m-%d"), "pior_fim": pior.strftime("%Y-%m-%d"),
                "melhor_inicio": m["inicio"][melhor].strftime("%Y-%m-%d"), "melhor_fim": melhor.strftime("%Y-%m-%d"),
                "negativas": float((r < 0).mean()),
                "venceu_cdi": venceu,
            }
            amostra = r.iloc[::-1].iloc[::5].iloc[::-1]  # conta do fim, para incluir a última data
            pontos[id_] = {"datas": [d.strftime("%Y-%m-%d") for d in amostra.index],
                           "valores": [round(float(x), 5) for x in amostra]}
        if resumo:
            saida.append({"anos": anos, "resumo": resumo, "curvas": pontos})
    return saida
