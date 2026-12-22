"""API e interface web do backtest de carteiras da B3."""
from __future__ import annotations

import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal

import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

import carteiras as salvas
import comentario
import metricas
import motor
import qualidade
from dados import cache, fontes, importacao
from dados.yahoo import FalhaYahoo, TickerSemDados

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("backtest")

VERSAO = os.environ.get("APP_VERSION", "dev")
DIAS_DEFASAGEM = 10  # tolerância para considerar um ativo "sem cotação recente"

@asynccontextmanager
async def _ciclo_de_vida(_app):
    # baixa os índices oficiais da B3 em segundo plano logo ao subir
    if os.environ.get("PRE_AQUECER", "1") == "1":
        threading.Thread(target=fontes.pre_aquecer, name="pre-aquecer", daemon=True).start()
    yield


app = FastAPI(title="Backtest B3", version=VERSAO, lifespan=_ciclo_de_vida)
app.add_middleware(GZipMiddleware, minimum_size=2000)  # as séries diárias e o Plotly encolhem bastante
_pool = ThreadPoolExecutor(max_workers=4)


# ---------------------------------------------------------------- modelos
class Ativo(BaseModel):
    ticker: str = Field(min_length=1, max_length=20)
    peso: float | None = None   # % (modo "peso")
    valor: float | None = None  # R$ (modo "valor")
    substituto: str | None = Field(default=None, max_length=20)  # ticker ou índice usado antes de o ativo existir

    @field_validator("ticker")
    @classmethod
    def _normaliza(cls, v: str) -> str:
        return fontes.normalizar_ticker(v)

    @field_validator("substituto")
    @classmethod
    def _normaliza_substituto(cls, v: str | None) -> str | None:
        return (fontes.normalizar_ticker(v) or None) if v else None


class PedidoJanela(BaseModel):
    tickers: list[str] = Field(min_length=1, max_length=50)
    substitutos: dict[str, str] = {}  # ticker -> substituto


FREQUENCIAS_APORTE = {"M": "mensal", "Q": "trimestral", "S": "semestral", "A": "anual"}


class PedidoBacktest(BaseModel):
    modo: Literal["peso", "valor"] = "peso"
    ativos: list[Ativo] = Field(min_length=1, max_length=50)
    valor_inicial: float | None = Field(default=None, gt=0)
    rebalanceamento: Literal["nenhum", "M", "Q", "S", "A"] = "nenhum"
    aporte: float | None = Field(default=None, ge=0)          # R$ por período; vazio/0 = sem aportes
    frequencia_aporte: Literal["M", "Q", "S", "A"] = "M"
    comparar_sem_rebalanceamento: bool = False
    comparativos: list[str] = []
    inicio: date | None = None
    fim: date | None = None


# ---------------------------------------------------------------- utilidades
def _data(ts: pd.Timestamp) -> str:
    return ts.strftime("%Y-%m-%d")


def _br(ts: pd.Timestamp) -> str:
    """Data para mensagens ao usuário (dd/mm/aaaa)."""
    return ts.strftime("%d/%m/%Y")


def _carregar_precos(tickers: list[str]) -> dict[str, pd.Series]:
    unicos = list(dict.fromkeys(fontes.normalizar_ticker(t) for t in tickers))
    resultados = dict(zip(unicos, _pool.map(_tentar_preco, unicos)))
    invalidos = [t for t, s in resultados.items() if s is None]
    if invalidos:
        raise HTTPException(422, f"Sem dados no Yahoo Finance para: {', '.join(invalidos)}")
    return resultados


def _tentar_preco(ticker: str) -> pd.Series | None:
    try:
        return fontes.preco(ticker)
    except TickerSemDados:
        return None
    except FalhaYahoo as exc:
        raise HTTPException(504, f"Falha ao consultar {ticker}: {exc}. Tente de novo.") from exc
    except Exception as exc:  # falha de rede etc.
        log.exception("erro ao baixar %s", ticker)
        raise HTTPException(502, f"Falha ao consultar dados de {ticker}: {exc}") from exc


def _serie_do_substituto(id_: str) -> tuple[pd.Series, str]:
    """(série, nome) de um substituto: índice da lista de comparativos ou ticker."""
    if id_ == "IPCA":
        raise HTTPException(422, "O IPCA é mensal e não serve de substituto")
    if id_ in fontes.COMPARATIVOS:
        achado = _tentar_comparativo(id_)
        if achado is None:
            raise HTTPException(502, f"Não foi possível obter {id_}, usado como substituto. Tente de novo.")
        return achado[0], achado[1]
    serie = _tentar_preco(id_)
    if serie is None:
        raise HTTPException(422, f"Sem dados para o substituto {id_}")
    return serie, id_


def _estender(ticker: str, serie: pd.Series, substituto: str) -> tuple[pd.Series, dict]:
    """Série prolongada para trás com o substituto e o que a tela precisa saber da emenda."""
    if substituto == ticker:
        raise HTTPException(422, f"{ticker} não pode ser substituto dele mesmo")
    outra, nome = _serie_do_substituto(substituto)
    completa = motor.emendar_antes(serie, outra)
    return completa, {
        "ticker": ticker, "substituto": substituto, "nome": nome,
        "emenda": _data(serie.index[0]), "inicio": _data(completa.index[0]),
        "estendeu": len(completa) > len(serie), "aderencia": metricas.aderencia(serie, outra),
    }


def _aplicar_substitutos(substitutos: dict[str, str | None], series: dict[str, pd.Series]
                         ) -> tuple[dict[str, pd.Series], list[dict]]:
    completas, emendas = dict(series), []
    for t, s in substitutos.items():
        if s and t in completas:
            completas[t], info = _estender(t, series[t], s)
            emendas.append(info)
    return completas, emendas


def _num(x: float, casas: int) -> str:
    return f"{x:.{casas}f}".replace(".", ",")


def _avisos_de_substitutos(emendas: list[dict], inicio, avisos: list[str]) -> list[dict]:
    """Avisa sobre os substitutos que entraram mesmo no período simulado; devolve só esses."""
    usadas = []
    for e in emendas:
        if not e["estendeu"]:
            texto = f"O substituto {e['nome']} não prolonga {e['ticker']}: não há dados dele antes de {_br(pd.Timestamp(e['emenda']))}."
        elif pd.Timestamp(e["emenda"]) > inicio:
            usadas.append(e)
            a = e["aderencia"]
            medida = ""
            if a and a["correlacao"] is not None:
                dif = a["diferenca_ao_ano"]
                medida = (f". No período em comum ({_num(a['anos'], 1)} anos), a correlação diária foi "
                          f"{_num(a['correlacao'], 2)} e {e['ticker']} rendeu {_num(abs(dif) * 100, 1)}% ao ano a "
                          f"{'menos' if dif < 0 else 'mais'} que o substituto")
            texto = (f"{e['ticker']} só tem cotação desde {_br(pd.Timestamp(e['emenda']))}; antes disso a simulação usa "
                     f"{e['nome']} como substituto, o que é uma aproximação{medida}.")
        else:
            continue
        if texto not in avisos:
            avisos.append(texto)
    return usadas


def _tentar_comparativo(chave: str):
    try:
        return fontes.comparativo(chave)
    except Exception:
        log.exception("erro ao baixar comparativo %s", chave)
        return None


def _pontos(serie: pd.Series) -> dict:
    return {
        "datas": [_data(d) for d in serie.index],
        "valores": [round(float(v), 4) for v in serie.values],
    }


# ---------------------------------------------------------------- rotas
@app.get("/healthz")
def healthz():
    return {"ok": True, "versao": VERSAO}


@app.get("/api/opcoes")
def opcoes():
    return {
        "versao": VERSAO,
        "comentario_ia": comentario.disponivel(),
        "comparativos": [
            {"id": k, "nome": nome, "aproximado": aprox}
            for k, (nome, _, aprox) in fontes.COMPARATIVOS.items()
        ],
        "rebalanceamentos": [{"id": k, "nome": v} for k, v in motor.REBALANCEAMENTOS.items()],
    }


@app.get("/api/validar")
def validar(ticker: str):
    t = fontes.normalizar_ticker(ticker)
    if not t:
        raise HTTPException(422, "Ticker vazio")
    serie = _tentar_preco(t)
    if serie is None:
        return {"ok": False, "ticker": t, "erro": "Sem dados no Yahoo Finance"}
    return {
        "ok": True,
        "ticker": t,
        "importado": importacao.info(t),
        "alertas": qualidade.problemas(serie),
        "inicio": _data(serie.index.min()),
        "fim": _data(serie.index.max()),
        "ultimo_preco": round(float(serie.iloc[-1]), 2),
    }


@app.post("/api/janela")
def janela(pedido: PedidoJanela):
    series, _ = _aplicar_substitutos(
        {fontes.normalizar_ticker(t): fontes.normalizar_ticker(s) for t, s in pedido.substitutos.items()},
        _carregar_precos(pedido.tickers))
    try:
        j = motor.calcular_janela(series)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {
        "inicio": _data(j.inicio),
        "fim": _data(j.fim),
        "limitante_inicio": j.limitante_inicio,
        "limitante_fim": j.limitante_fim,
        "ativos": {
            t: {"inicio": _data(s.index.min()), "fim": _data(s.index.max())}
            for t, s in series.items()
        },
    }


@app.get("/api/substituto")
def avaliar_substituto(ticker: str, substituto: str):
    """Até onde o substituto prolonga o ativo e quanto os dois andaram juntos."""
    t, s = fontes.normalizar_ticker(ticker), fontes.normalizar_ticker(substituto)
    if not t or not s:
        raise HTTPException(422, "Informe o ticker e o substituto")
    return _estender(t, _carregar_precos([t])[t], s)[1]


def _pesos_da_carteira(c, prefixo: str = "") -> tuple[dict[str, float], float, bool]:
    """Valida a carteira e devolve (pesos que somam 1, valor inicial, se há valor em R$)."""
    tickers = [a.ticker for a in c.ativos]
    if len(set(tickers)) != len(tickers):
        raise HTTPException(422, f"{prefixo}Há tickers repetidos na carteira")
    if c.modo == "valor":
        if any(a.valor is None for a in c.ativos):
            raise HTTPException(422, f"{prefixo}Informe o aporte (R$) de todos os ativos")
        try:
            pesos, valor_inicial = motor.pesos_de_valores({a.ticker: a.valor for a in c.ativos})
        except ValueError as exc:
            raise HTTPException(422, f"{prefixo}{exc}") from exc
        tem_valor = True
    else:
        if any(a.peso is None or a.peso < 0 for a in c.ativos):
            raise HTTPException(422, f"{prefixo}Informe pesos não negativos para todos os ativos")
        soma = sum(a.peso for a in c.ativos)
        if abs(soma - 100) > 0.01:
            raise HTTPException(422, f"{prefixo}Os pesos somam {soma:.2f}% (precisam somar 100%)")
        pesos = {a.ticker: a.peso / 100 for a in c.ativos}
        tem_valor = c.valor_inicial is not None
        valor_inicial = c.valor_inicial or 100.0
    pesos = {t: w for t, w in pesos.items() if w > 0}
    if not pesos:
        raise HTTPException(422, f"{prefixo}A carteira não tem nenhum ativo com peso positivo")
    if getattr(c, "aporte", None) and not tem_valor:
        raise HTTPException(422, f"{prefixo}Para aportes periódicos, informe o valor inicial (R$) da carteira")
    return pesos, valor_inicial, tem_valor


def _resumo_aporte(c) -> str:
    if not getattr(c, "aporte", None):
        return ""
    valor = f"{c.aporte:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"aporte de R$ {valor} {FREQUENCIAS_APORTE[c.frequencia_aporte]}"


def _extras_aporte(patrimonio: pd.Series, entradas: list) -> dict:
    """Métricas de quem aportou: total aportado, patrimônio final, lucro e TIR."""
    aportado = sum(v for _, v in entradas)
    final = float(patrimonio.iloc[-1])
    return {
        "total_aportado": aportado,
        "patrimonio_final": final,
        "lucro": final - aportado,
        "tir": metricas.tir(entradas, patrimonio.index[-1], final),
    }


def _ajustar_periodo(pedido, jan: motor.Janela, avisos: list[str]) -> tuple[pd.Timestamp, pd.Timestamp]:
    inicio = max(pd.Timestamp(pedido.inicio), jan.inicio) if pedido.inicio else jan.inicio
    fim = min(pd.Timestamp(pedido.fim), jan.fim) if pedido.fim else jan.fim
    if pedido.inicio and pd.Timestamp(pedido.inicio) < jan.inicio:
        avisos.append(
            f"Início ajustado para {_br(jan.inicio)}: {jan.limitante_inicio} não tem cotação antes disso."
        )
    return inicio, fim


def _avisos_de_dados(series: dict[str, pd.Series], inicio, fim, avisos: list[str],
                     completas: list[tuple[str, pd.Series]] | None = None) -> None:
    """`completas`: séries já com os substitutos, para verificar a qualidade do que foi simulado."""
    hoje = pd.Timestamp.today().normalize()
    for t, s in series.items():
        imp = importacao.info(t)
        if imp:
            ini_imp, fim_imp = pd.Timestamp(imp["inicio"]), pd.Timestamp(imp["fim"])
            fora = [f"antes de {_br(ini_imp)}"] if s.index.min() < ini_imp and inicio < ini_imp else []
            fora += [f"depois de {_br(fim_imp)}"] if s.index.max() > fim_imp and fim > fim_imp else []
            yahoo_fora = f"; {' e '.join(fora)}, segue com as variações do Yahoo" if fora else ""
            avisos.append(
                f"{t} usa dados importados de \"{imp['arquivo']}\" (coluna \"{imp['coluna']}\", "
                f"{_br(ini_imp)} a {_br(fim_imp)}) no lugar do Yahoo{yahoo_fora}. "
                "Preços usados como estão no arquivo, sem ajuste por proventos."
            )
    for t, s in series.items():
        if (hoje - s.index.max()).days > DIAS_DEFASAGEM:
            avisos.append(f"{t} não tem cotação desde {_br(s.index.max())} (deslistado ou ticker trocado?).")
    for t, s in completas if completas is not None else series.items():
        achados = qualidade.problemas(s, inicio, fim)
        if achados:
            mais = f" e mais {len(achados) - 2} trecho(s)" if len(achados) > 2 else ""
            texto = (f"Dados suspeitos de {t}: {'; '.join(achados[:2])}{mais}. Pode ser falta de "
                     "negócios (ativo pouco líquido na época) ou erro na fonte; o resultado pode estar distorcido.")
            if texto not in avisos:
                avisos.append(texto)


def _aviso_de_atraso(pedido, jan: motor.Janela, avisos: list[str]) -> None:
    """Avisa quando a simulação para antes do último pregão porque falta cotação recente na fonte."""
    fechamento = pd.Timestamp(cache.ultimo_fechamento().date())
    if (pedido.fim and pd.Timestamp(pedido.fim) < jan.fim) or (fechamento - jan.fim).days > DIAS_DEFASAGEM:
        return  # fim escolhido pelo usuário, ou ativo parado há muito tempo (já tem aviso próprio)
    if len(pd.bdate_range(jan.fim, fechamento)) - 1 >= 2:
        avisos.append(f"A simulação vai até {_br(jan.fim)}: a fonte ainda não tem cotação mais recente de {jan.limitante_fim}.")


def _alinhar(series: dict[str, pd.Series], inicio, fim) -> pd.DataFrame:
    try:
        return motor.alinhar(series, inicio, fim)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _adicionar_comparativos(pedidos, base: pd.Series, resultado_series: list, curvas: dict,
                            avisos: list[str]):
    """Baixa os comparativos e os alinha à curva-base (cada um parte do valor da base na
    data em que passa a existir). Devolve (CDI ou None, IPCA ou None, séries para a correlação)."""
    pedidos_cmp = [c for c in dict.fromkeys(pedidos) if c in fontes.COMPARATIVOS]
    chaves = list(dict.fromkeys(pedidos_cmp + ["CDI", "IPCA"]))  # Sharpe e retorno real
    brutos = dict(zip(chaves, _pool.map(_tentar_comparativo, chaves)))
    cdi = brutos["CDI"][0] if brutos.get("CDI") else None
    if cdi is None:
        avisos.append("Não foi possível obter o CDI; o índice de Sharpe não foi calculado.")
    ipca = brutos["IPCA"][0] if brutos.get("IPCA") else None
    if ipca is None:
        avisos.append("Não foi possível obter o IPCA; o retorno real não foi calculado.")

    para_correlacao: dict[str, tuple[str, pd.Series]] = {}
    for chave in pedidos_cmp:
        if brutos.get(chave) is None:
            if chave in ("CDI", "IPCA"):
                continue  # já avisado acima
            avisos.append(f"Não foi possível obter {fontes.COMPARATIVOS[chave][0]}.")
            continue
        bruto, nome, aprox, aviso_fonte = brutos[chave]
        if aviso_fonte:
            avisos.append(aviso_fonte)
        if chave == "IPCA":
            bruto = motor.ancorar_fim_de_mes(bruto, base.index)
        alinhado = bruto.reindex(bruto.index.union(base.index)).ffill()
        alinhado = alinhado.reindex(base.index).loc[bruto.index.min():].dropna()
        if len(alinhado) < 2:
            avisos.append(f"{nome} não tem dados no período simulado.")
            continue
        base_data = alinhado.index[0]
        rebased = alinhado / alinhado.iloc[0] * base.loc[base_data]
        if base_data > base.index[0]:
            avisos.append(f"{nome} só tem dados a partir de {_br(base_data)}; a linha começa nessa data.")
        resultado_series.append({"id": chave, "nome": nome, "tipo": "comparativo",
                                 "aproximado": aprox, **_pontos(rebased)})
        if chave not in ("CDI", "IPCA"):  # quase sem variação: correlação sem sentido
            para_correlacao[chave] = (nome, alinhado)
        curvas[chave] = (nome, rebased)
    return cdi, ipca, para_correlacao


def _tabelas(curvas: dict, cdi, ipca) -> tuple[list, dict, list]:
    tabela = []
    for id_, (nome, serie) in curvas.items():
        # Sharpe não faz sentido para a própria taxa livre de risco nem para a inflação
        m = metricas.calcular(serie, None if id_ in ("CDI", "IPCA") else cdi)
        inflacao = None if ipca is None or id_ == "IPCA" else metricas.inflacao_ao_ano(
            ipca, serie.index[0], serie.index[-1])
        m["real_ao_ano"] = None if inflacao is None or m["cagr"] is None else (1 + m["cagr"]) / (1 + inflacao) - 1
        m["abaixo_do_pico"] = metricas.tempo_abaixo_do_pico(serie)
        tabela.append({"id": id_, "nome": nome, **m})
    mensais = {id_: metricas.retornos_mensais(serie) for id_, (_, serie) in curvas.items()}
    moveis = metricas.janelas_moveis({id_: serie for id_, (_, serie) in curvas.items()}, cdi)
    return tabela, mensais, moveis


def _janela_dict(jan: motor.Janela) -> dict:
    return {"inicio": _data(jan.inicio), "fim": _data(jan.fim),
            "limitante_inicio": jan.limitante_inicio, "limitante_fim": jan.limitante_fim}


@app.post("/api/backtest")
def backtest(pedido: PedidoBacktest):
    avisos: list[str] = []
    pesos, valor_inicial, tem_valor = _pesos_da_carteira(pedido)

    originais = _carregar_precos(list(pesos))
    series, emendas = _aplicar_substitutos({a.ticker: a.substituto for a in pedido.ativos}, originais)
    try:
        jan = motor.calcular_janela(series)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    inicio, fim = _ajustar_periodo(pedido, jan, avisos)
    _aviso_de_atraso(pedido, jan, avisos)
    substituidos = _avisos_de_substitutos(emendas, inicio, avisos)
    _avisos_de_dados(originais, inicio, fim, avisos, list(series.items()))
    precos = _alinhar(series, inicio, fim)

    nome_rebal = motor.REBALANCEAMENTOS[pedido.rebalanceamento]
    aporte = pedido.aporte or 0.0
    sim = motor.simular_completo(precos, pesos, valor_inicial, pedido.rebalanceamento,
                                 aporte, pedido.frequencia_aporte)
    com_aportes = bool(sim.fluxos)
    if aporte and not com_aportes:
        avisos.append("O período é curto demais para haver aportes: nenhum aporte foi feito.")
    # com aportes, as curvas (e as métricas) usam a cota; o patrimônio em R$ vai à parte
    carteira = sim.cotas
    entradas = [(carteira.index[0], valor_inicial)] + sim.fluxos
    resultado_series = [{"id": "carteira", "nome": f"Carteira ({nome_rebal.lower()})",
                         "tipo": "carteira", "aproximado": False, **_pontos(carteira)}]
    curvas = {"carteira": (resultado_series[0]["nome"], carteira)}
    patrimonios = {"carteira": sim.valor}

    if pedido.comparar_sem_rebalanceamento and pedido.rebalanceamento != "nenhum":
        sim_bh = motor.simular_completo(precos, pesos, valor_inicial, "nenhum", aporte, pedido.frequencia_aporte)
        nome = "Carteira (comprar e segurar)"
        resultado_series.append({"id": "carteira_bh", "nome": nome, "tipo": "carteira",
                                 "aproximado": False, **_pontos(sim_bh.cotas)})
        curvas["carteira_bh"] = (nome, sim_bh.cotas)
        patrimonios["carteira_bh"] = sim_bh.valor

    cdi, ipca, para_correlacao = _adicionar_comparativos(pedido.comparativos, carteira, resultado_series,
                                                   curvas, avisos)
    tabela, mensais, moveis = _tabelas(curvas, cdi, ipca)
    if com_aportes:
        # comparativos recebem os mesmos aportes nas mesmas datas
        for id_, (_, serie) in curvas.items():
            if id_ not in patrimonios:
                inicio_cmp = serie.index[0]
                inicial = float(sim.valor.loc[inicio_cmp])
                fluxos_cmp = [f for f in sim.fluxos if f[0] > inicio_cmp]
                patrimonios[id_] = motor.aplicar_fluxos(serie, inicial, fluxos_cmp)
        for item in resultado_series:
            item["patrimonio"] = _pontos(patrimonios[item["id"]])["valores"]
        for linha in tabela:
            pat = patrimonios[linha["id"]]
            ent = [(pat.index[0], float(pat.iloc[0]))] + [f for f in sim.fluxos if f[0] > pat.index[0]]
            linha.update(_extras_aporte(pat, ent))
    corr = metricas.correlacao(
        {t: precos[t] for t in pesos} | {n: s for n, s in para_correlacao.values()}
    )
    corr["ativos"] = list(pesos)
    contrib = metricas.contribuicoes(sim.ganhos, sim.valor, sim.cotas)
    dos_ativos = {t: metricas.calcular(precos[t]) for t in pesos}

    return {
        "modo": "backtest",
        "janela": _janela_dict(jan),
        "periodo": {"inicio": _data(carteira.index[0]), "fim": _data(carteira.index[-1])},
        "valor_inicial": valor_inicial,
        "tem_valor": tem_valor,
        "series": resultado_series,
        "metricas": tabela,
        "mensais": mensais,
        "janelas_moveis": moveis,
        "substitutos": substituidos,
        "correlacao": corr,
        "pesos": [
            {"ticker": t, "inicial": pesos[t], "medio": sim.pesos_medios[t], "final": sim.pesos_finais[t],
             "retorno_ativo": dos_ativos[t]["retorno_total"], "volatilidade": dos_ativos[t]["volatilidade"],
             "contribuicao": contrib[t]["retorno"], "ganho": contrib[t]["ganho"], "risco": contrib[t]["risco"]}
            for t in pesos
        ],
        "aportes": {
            "valor": aporte,
            "frequencia": pedido.frequencia_aporte,
            "quantidade": len(sim.fluxos),
            "total_aportado": float(sim.aportado.iloc[-1]),
            "aportado": _pontos(sim.aportado),
            "tir": metricas.tir(entradas, sim.valor.index[-1], float(sim.valor.iloc[-1])),
        } if com_aportes else None,
        "avisos": avisos,
    }


# ---------------------------------------------------------------- comparação de carteiras
MAX_COMPARADAS = 5


class CarteiraComparada(BaseModel):
    nome: str = Field(min_length=1, max_length=80)
    modo: Literal["peso", "valor"] = "peso"
    ativos: list[Ativo] = Field(min_length=1, max_length=50)
    valor_inicial: float | None = Field(default=None, gt=0)
    rebalanceamento: Literal["nenhum", "M", "Q", "S", "A"] = "nenhum"
    aporte: float | None = Field(default=None, ge=0)
    frequencia_aporte: Literal["M", "Q", "S", "A"] = "M"


class PedidoComparacao(BaseModel):
    carteiras: list[CarteiraComparada] = Field(min_length=2, max_length=MAX_COMPARADAS)
    comparativos: list[str] = []
    inicio: date | None = None
    fim: date | None = None


def _composicao(pesos: dict[str, float], rebal: str) -> str:
    partes = " · ".join(f"{t} {w * 100:.4g}%".replace(".", ",") for t, w in pesos.items())
    return f"{partes} · {motor.REBALANCEAMENTOS[rebal].lower()}"


@app.post("/api/comparar")
def comparar(pedido: PedidoComparacao):
    """Roda várias carteiras na mesma janela (a comum a todas), todas na base 100."""
    avisos: list[str] = []
    nomes: list[str] = []
    for c in pedido.carteiras:  # nomes repetidos ganham sufixo
        nome, n = " ".join(c.nome.split()), 1
        while nome in nomes:
            n += 1
            nome = f"{' '.join(c.nome.split())} ({n})"
        nomes.append(nome)
    preparadas = [_pesos_da_carteira(c, prefixo=f"{nomes[i]}: ") for i, c in enumerate(pedido.carteiras)]
    pesos_por = [p[0] for p in preparadas]

    todos = list(dict.fromkeys(t for p in pesos_por for t in p))
    originais = _carregar_precos(todos)
    # o mesmo ativo pode ter substitutos diferentes em cada carteira: séries por carteira
    series_por, emendas = [], []
    for c, pesos in zip(pedido.carteiras, pesos_por):
        s, e = _aplicar_substitutos({a.ticker: a.substituto for a in c.ativos}, {t: originais[t] for t in pesos})
        series_por.append(s)
        emendas += e

    janelas = []
    for i in range(len(pesos_por)):
        try:
            janelas.append(motor.calcular_janela(series_por[i]))
        except ValueError as exc:
            raise HTTPException(422, f"{nomes[i]}: {exc}") from exc
    i_ini = max(range(len(janelas)), key=lambda i: janelas[i].inicio)
    i_fim = min(range(len(janelas)), key=lambda i: janelas[i].fim)
    comum = motor.Janela(
        janelas[i_ini].inicio, janelas[i_fim].fim,
        f"{nomes[i_ini]} ({janelas[i_ini].limitante_inicio})",
        f"{nomes[i_fim]} ({janelas[i_fim].limitante_fim})",
    )
    if comum.inicio >= comum.fim:
        raise HTTPException(422, "As carteiras não têm período em comum")
    inicio, fim = _ajustar_periodo(pedido, comum, avisos)
    _aviso_de_atraso(pedido, comum, avisos)
    if not pedido.inicio and any(j.inicio < comum.inicio for j in janelas):
        avisos.append(f"Janela comum a todas as carteiras começa em {_br(comum.inicio)}, "
                      f"limitada por {comum.limitante_inicio}.")
    substituidos = _avisos_de_substitutos(emendas, inicio, avisos)
    _avisos_de_dados(originais, inicio, fim, avisos, [par for s in series_por for par in s.items()])

    base = 100.0
    resultado_series, curvas, composicao = [], {}, {}
    for i, (c, pesos) in enumerate(zip(pedido.carteiras, pesos_por)):
        precos = _alinhar(series_por[i], inicio, fim)
        # cada carteira simula com o próprio valor inicial e aportes; compara-se a cota, na base 100
        sim = motor.simular_completo(precos, pesos, preparadas[i][1], c.rebalanceamento,
                                     c.aporte or 0.0, c.frequencia_aporte)
        valores = sim.cotas / sim.cotas.iloc[0] * base
        id_ = f"c{i}"
        resultado_series.append({"id": id_, "nome": nomes[i], "tipo": "carteira",
                                 "aproximado": False, **_pontos(valores)})
        curvas[id_] = (nomes[i], valores)
        composicao[id_] = " · ".join(filter(None, [_composicao(pesos, c.rebalanceamento), _resumo_aporte(c)]))

    # referência para os comparativos: todas as datas das carteiras, na base 100
    indice = sorted(set().union(*(v.index for _, v in curvas.values())))
    referencia = pd.Series(base, index=pd.DatetimeIndex(indice))
    cdi, ipca, para_correlacao = _adicionar_comparativos(pedido.comparativos, referencia, resultado_series,
                                                   curvas, avisos)
    tabela, mensais, moveis = _tabelas(curvas, cdi, ipca)
    corr = metricas.correlacao(
        {n: v for n, v in _curvas_carteiras(curvas)} | {n: s for n, s in para_correlacao.values()}
    )
    corr["ativos"] = list(nomes)
    periodo_ini = min(v.index[0] for _, v in _curvas_carteiras(curvas))
    periodo_fim = max(v.index[-1] for _, v in _curvas_carteiras(curvas))

    return {
        "modo": "comparacao",
        "janela": _janela_dict(comum),
        "periodo": {"inicio": _data(periodo_ini), "fim": _data(periodo_fim)},
        "valor_inicial": base,
        "tem_valor": False,
        "series": resultado_series,
        "metricas": tabela,
        "mensais": mensais,
        "janelas_moveis": moveis,
        "substitutos": substituidos,
        "correlacao": corr,
        "composicao": composicao,
        "pesos": [],
        "avisos": avisos,
    }


def _curvas_carteiras(curvas: dict):
    """(nome, série) só das carteiras (ids c0, c1...), na ordem."""
    return [(nome, serie) for id_, (nome, serie) in curvas.items() if id_.startswith("c") and id_[1:].isdigit()]


# ---------------------------------------------------------------- importação manual de séries
class PedidoConfirmarImportacao(BaseModel):
    token: str = Field(min_length=8, max_length=64)
    ticker: str = Field(min_length=1, max_length=20)
    coluna: int = Field(ge=0)


@app.post("/api/importacao/analisar")
async def analisar_importacao(request: Request, nome: str = "arquivo"):
    """Recebe o arquivo (corpo cru: CSV ou XLSX) e devolve as colunas encontradas e a sugerida."""
    conteudo = bytearray()
    async for parte in request.stream():
        conteudo += parte
        if len(conteudo) > importacao.MAX_BYTES:
            raise HTTPException(413, "Arquivo grande demais (máximo 20 MB)")
    try:
        linhas = importacao.ler_linhas(bytes(conteudo), nome)
        analise = importacao.analisar(linhas)
    except importacao.ArquivoInvalido as exc:
        raise HTTPException(422, f"Não consegui ler o arquivo: {exc}") from exc
    token = importacao.guardar_analise(linhas, analise, nome[:120])
    return {"token": token, **{k: v for k, v in analise.items() if not k.startswith("_")}}


@app.post("/api/importacao/confirmar")
def confirmar_importacao(pedido: PedidoConfirmarImportacao):
    ticker = fontes.normalizar_ticker(pedido.ticker)
    try:
        pendente = importacao.pegar_analise(pedido.token)
        serie = importacao.extrair(pendente["linhas"], pendente["analise"], pedido.coluna)
    except importacao.ArquivoInvalido as exc:
        raise HTTPException(422, str(exc)) from exc
    nome_col = next(c["nome"] for c in pendente["analise"]["colunas"] if c["indice"] == pedido.coluna)
    info = importacao.salvar(ticker, serie, pendente["arquivo"], nome_col)
    return {**info, "alertas": qualidade.problemas(serie)}


@app.get("/api/importados")
def listar_importados():
    return importacao.listar()


@app.delete("/api/importados/{ticker}", status_code=204)
def remover_importado(ticker: str):
    if not importacao.remover(fontes.normalizar_ticker(ticker)):
        raise HTTPException(404, "Esse ticker não tem dados importados")


# ---------------------------------------------------------------- comentário por IA
class PedidoComentario(BaseModel):
    resumo: dict
    refazer: bool = False


@app.post("/api/comentario")
def gerar_comentario(pedido: PedidoComentario):
    try:
        return comentario.gerar(pedido.resumo, pedido.refazer)
    except comentario.ComentarioIndisponivel as exc:
        raise HTTPException(503, str(exc)) from exc
    except comentario.ComentarioRecusado as exc:
        raise HTTPException(422, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(413, str(exc)) from exc
    except comentario.ErroAPI as exc:
        if exc.status == 502:
            log.warning("erro da API da Anthropic: %s", exc)
        raise HTTPException(exc.status, str(exc)) from exc


# ---------------------------------------------------------------- carteiras salvas
class PedidoImportar(BaseModel):
    carteiras: list[salvas.Carteira] = Field(max_length=500)


@app.get("/api/carteiras")
def listar_carteiras():
    return salvas.listar()


@app.get("/api/carteiras/exportar")
def exportar_carteiras():
    nome = f"carteiras-backtest-b3-{pd.Timestamp.today():%Y-%m-%d}.json"
    return JSONResponse(salvas.exportar(), headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@app.post("/api/carteiras/importar")
def importar_carteiras(pedido: PedidoImportar):
    return salvas.importar(pedido.carteiras)


@app.get("/api/carteiras/{id_}")
def obter_carteira(id_: int):
    c = salvas.obter(id_)
    if c is None:
        raise HTTPException(404, "Carteira não encontrada")
    return c


@app.post("/api/carteiras", status_code=201)
def criar_carteira(c: salvas.Carteira):
    try:
        return salvas.criar(c)
    except salvas.NomeEmUso as exc:
        raise HTTPException(409, f'Já existe uma carteira chamada "{c.nome}"') from exc


@app.put("/api/carteiras/{id_}")
def atualizar_carteira(id_: int, c: salvas.Carteira):
    try:
        nova = salvas.atualizar(id_, c)
    except salvas.NomeEmUso as exc:
        raise HTTPException(409, f'Já existe uma carteira chamada "{c.nome}"') from exc
    if nova is None:
        raise HTTPException(404, "Carteira não encontrada")
    return nova


@app.delete("/api/carteiras/{id_}", status_code=204)
def excluir_carteira(id_: int):
    if not salvas.excluir(id_):
        raise HTTPException(404, "Carteira não encontrada")


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="static")


def reduzir_privilegios() -> None:
    """Se o processo começou como root (padrão no CasaOS), entrega a pasta de dados
    ao usuário PUID:PGID e passa a rodar como ele."""
    if not hasattr(os, "geteuid") or os.geteuid() != 0:
        return
    uid = int(os.environ.get("PUID", "1000"))
    gid = int(os.environ.get("PGID", "1000"))
    if uid == 0:
        return
    pasta = Path(os.environ.get("DATA_DIR", "/data"))
    pasta.mkdir(parents=True, exist_ok=True)
    for caminho in [pasta, *pasta.rglob("*")]:
        os.chown(caminho, uid, gid)
    os.setgroups([])
    os.setgid(gid)
    os.setuid(uid)
    log.info("rodando como %s:%s", uid, gid)


if __name__ == "__main__":
    import uvicorn

    reduzir_privilegios()
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
