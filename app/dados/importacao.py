"""Importação manual de séries de preço (CSV ou Excel) para substituir o Yahoo.

Serve para os casos em que o Yahoo falha ou tem dados com defeito (ex.: o B5P211,
com preço congelado de 03/2022 a 01/2026). O arquivo pode vir de qualquer fonte
(gestora, B3, Investing...): o leitor acha a coluna de datas e as colunas numéricas,
inclusive com cabeçalho em duas linhas, e sugere a de preço de fechamento.

As séries importadas ficam em importados.sqlite, separado do cache, e valem para o
ticker em todo o app até serem removidas.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
import zipfile

import pandas as pd

from .cache import pasta_dados

MAX_BYTES = 20 * 1024 * 1024
MIN_LINHAS = 20
VALIDADE_ANALISE = 15 * 60  # segundos que uma análise fica guardada esperando a confirmação

_lock = threading.Lock()
_analises: dict[str, dict] = {}


class ArquivoInvalido(ValueError):
    pass


# ---------------------------------------------------------------- leitura do arquivo
def _linhas_excel(conteudo: bytes) -> list[list]:
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    except Exception as exc:  # arquivo corrompido ou que não é xlsx
        raise ArquivoInvalido(f"não consegui abrir a planilha ({type(exc).__name__})") from exc
    melhor: list[list] = []
    for ws in wb.worksheets:  # usa a aba com mais datas
        linhas = [list(l) for l in ws.iter_rows(values_only=True)]
        if sum(1 for l in linhas if l and any(_data(c) for c in l[:3])) > \
           sum(1 for l in melhor if l and any(_data(c) for c in l[:3])):
            melhor = linhas
    wb.close()
    return melhor


def _linhas_csv(conteudo: bytes) -> list[list]:
    for cod in ("utf-8-sig", "latin-1"):
        try:
            texto = conteudo.decode(cod)
            break
        except UnicodeDecodeError:
            continue
    amostra = "\n".join(texto.splitlines()[:50])
    delim = max(";,\t|", key=amostra.count) if amostra else ";"
    return [l for l in csv.reader(io.StringIO(texto), delimiter=delim)]


def ler_linhas(conteudo: bytes, nome: str) -> list[list]:
    if len(conteudo) > MAX_BYTES:
        raise ArquivoInvalido("arquivo grande demais (máximo 20 MB)")
    if conteudo[:2] == b"PK" and zipfile.is_zipfile(io.BytesIO(conteudo)):
        return _linhas_excel(conteudo)
    if nome.lower().endswith(".xls"):
        raise ArquivoInvalido("formato .xls antigo não é aceito; salve como .xlsx ou .csv")
    if nome.lower().endswith(".xlsx"):
        raise ArquivoInvalido("a planilha está corrompida ou não é um .xlsx de verdade")
    return _linhas_csv(conteudo)


# ---------------------------------------------------------------- interpretação de células
# em caso de empate vale o primeiro: o formato brasileiro tem preferência sobre o americano
_FORMATOS_DATA = ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d",
                  "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y")
_AMERICANO = {"%d/%m/%Y": "%m/%d/%Y", "%d/%m/%y": "%m/%d/%y", "%d-%m-%Y": "%m-%d-%Y"}


def _formato_da_coluna(valores: list) -> tuple[str, bool]:
    """(formato que lê mais datas da coluna, se dia e mês são ambíguos).

    O formato é decidido pela coluna inteira: célula a célula, 01/02 americano seria lido
    como 1º de fevereiro e 02/13 seria descartado, misturando a série sem avisar."""
    textos = [v for v in valores if isinstance(v, str) and v.strip()]
    lidas = {f: sum(1 for v in textos if _data(v, (f,))) for f in _FORMATOS_DATA}
    melhor = max(_FORMATOS_DATA, key=lidas.__getitem__)
    outro = _AMERICANO.get(melhor)
    ambiguo = bool(outro and lidas[melhor] and lidas[melhor] == lidas[outro]
                   and any(_data(v, (melhor,)) != _data(v, (outro,)) for v in textos))
    return melhor, ambiguo


def _data(v, formatos=_FORMATOS_DATA) -> dt.date | None:
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, str):
        t = re.split(r"[ T]", v.strip(), maxsplit=1)[0]  # sem a hora, se houver
        for f in formatos:
            try:
                d = dt.datetime.strptime(t, f).date()
                if 1990 <= d.year <= 2100:
                    return d
            except ValueError:
                continue
    return None


def _numero(v) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if not isinstance(v, str):
        return None
    t = v.strip().replace("R$", "").replace("\xa0", "").replace(" ", "")
    if not t or not re.fullmatch(r"-?[\d.,]+", t):
        return None
    if "," in t and "." in t:  # o último separador é o decimal
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") > 1:  # 1.234.567 = milhares
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def _pontuar_coluna(nome: str) -> int:
    n = _sem_acento(nome)
    p = 0
    if any(k in n for k in ("fech", "close", "ultimo", "ult.")):
        p += 3
    if any(k in n for k in ("bolsa", "cotacao", "preco", "price", "adj")):
        p += 2
    if any(k in n for k in ("patrim", "volume", "agio", "desagio", "%", "pontos", "quant", "negocio",
                            "abert", "open", "minim", "maxim", "high", "low", "medio")):
        p -= 3
    return p


# ---------------------------------------------------------------- análise
def analisar(linhas: list[list]) -> dict:
    largura = max((len(l) for l in linhas), default=0)
    if largura < 2:
        raise ArquivoInvalido("não encontrei colunas no arquivo")
    linhas = [list(l) + [None] * (largura - len(l)) for l in linhas]

    contagem = [sum(1 for l in linhas if _data(l[c])) for c in range(largura)]
    col_data = max(range(largura), key=contagem.__getitem__)
    formato, ambiguo = _formato_da_coluna([l[col_data] for l in linhas])

    def data(l):
        return _data(l[col_data], (formato,))

    dados = [l for l in linhas if data(l)]
    if len(dados) < MIN_LINHAS:
        raise ArquivoInvalido(f"encontrei só {len(dados)} linhas com data (mínimo {MIN_LINHAS})")

    # cabeçalho: até duas linhas não vazias acima da primeira linha com data
    primeira = next(i for i, l in enumerate(linhas) if data(l))
    descartadas = sum(1 for l in linhas[primeira:] if l[col_data] not in (None, "") and not data(l))
    acima = [l for l in linhas[:primeira] if any(c not in (None, "") for c in l)][-2:]
    nomes = []
    preenchido = [None] * largura
    if len(acima) == 2:  # célula mesclada vem só na primeira coluna: propaga para a direita
        ultimo = None
        for c in range(largura):
            v = acima[0][c]
            ultimo = str(v).strip() if v not in (None, "") else ultimo
            preenchido[c] = ultimo
    for c in range(largura):
        partes = []
        if len(acima) == 2 and preenchido[c]:
            partes.append(preenchido[c])
        if acima and acima[-1][c] not in (None, ""):
            partes.append(str(acima[-1][c]).strip())
        nome = " · ".join(dict.fromkeys(" ".join(p.split()) for p in partes)) or f"Coluna {c + 1}"
        nomes.append(nome)

    colunas = []
    for c in range(largura):
        if c == col_data:
            continue
        valores = [_numero(l[c]) for l in dados]
        positivos = [v for v in valores if v is not None and v > 0]
        if len(positivos) < 0.8 * len(dados):
            continue
        ordenados = sorted(((data(l), _numero(l[c])) for l in dados), key=lambda x: x[0])
        validos = [(d, v) for d, v in ordenados if v is not None and v > 0]
        colunas.append({
            "indice": c, "nome": nomes[c], "pontos": len(validos),
            "primeiro": {"data": validos[0][0].isoformat(), "valor": validos[0][1]},
            "ultimo": {"data": validos[-1][0].isoformat(), "valor": validos[-1][1]},
        })
    if not colunas:
        raise ArquivoInvalido("não encontrei nenhuma coluna de preço (números positivos ao lado das datas)")

    sugerida = max(colunas, key=lambda x: (_pontuar_coluna(x["nome"]), -x["indice"]))
    datas = sorted(data(l) for l in dados)
    return {
        "coluna_data": nomes[col_data], "linhas": len(dados),
        "inicio": datas[0].isoformat(), "fim": datas[-1].isoformat(),
        "colunas": colunas, "sugerida": sugerida["indice"],
        "formato_data": formato.replace("%d", "dd").replace("%m", "mm").replace("%Y", "aaaa").replace("%y", "aa"),
        "data_ambigua": ambiguo, "descartadas": descartadas,
        "_col_data": col_data, "_formato": formato,
    }


def extrair(linhas: list[list], analise: dict, coluna: int) -> pd.Series:
    if coluna not in {c["indice"] for c in analise["colunas"]}:
        raise ArquivoInvalido("coluna inválida")
    cd = analise["_col_data"]
    pontos = {}
    for l in linhas:
        if len(l) <= max(cd, coluna):
            continue
        d, v = _data(l[cd], (analise["_formato"],)), _numero(l[coluna])
        if d and v is not None and v > 0:
            pontos[pd.Timestamp(d)] = v
    serie = pd.Series(pontos, dtype=float).sort_index()
    if len(serie) < MIN_LINHAS:
        raise ArquivoInvalido("poucos pontos válidos nessa coluna")
    return serie


# ---------------------------------------------------------------- análise pendente (entre enviar e confirmar)
def guardar_analise(linhas: list[list], analise: dict, arquivo: str) -> str:
    agora = time.time()
    with _lock:
        for k in [k for k, v in _analises.items() if agora - v["quando"] > VALIDADE_ANALISE]:
            del _analises[k]
        while len(_analises) >= 5:  # memória limitada: descarta a mais antiga
            del _analises[min(_analises, key=lambda k: _analises[k]["quando"])]
        token = secrets.token_urlsafe(16)
        _analises[token] = {"linhas": linhas, "analise": analise, "arquivo": arquivo, "quando": agora}
    return token


def pegar_analise(token: str) -> dict:
    with _lock:
        a = _analises.get(token)
    if not a:
        raise ArquivoInvalido("a análise expirou; envie o arquivo de novo")
    return a


# ---------------------------------------------------------------- séries importadas
def _conectar() -> sqlite3.Connection:
    con = sqlite3.connect(pasta_dados() / "importados.sqlite", timeout=30)
    con.execute("CREATE TABLE IF NOT EXISTS importados (ticker TEXT PRIMARY KEY, dados TEXT NOT NULL,"
                " arquivo TEXT NOT NULL, coluna TEXT NOT NULL, inicio TEXT NOT NULL, fim TEXT NOT NULL,"
                " pontos INTEGER NOT NULL, criado REAL NOT NULL)")
    return con


def salvar(ticker: str, serie: pd.Series, arquivo: str, coluna: str) -> dict:
    dados = json.dumps({"d": [d.strftime("%Y-%m-%d") for d in serie.index], "v": serie.tolist()})
    info = {"ticker": ticker, "arquivo": arquivo, "coluna": coluna, "inicio": serie.index[0].strftime("%Y-%m-%d"),
            "fim": serie.index[-1].strftime("%Y-%m-%d"), "pontos": int(len(serie))}
    with _lock, _conectar() as con:
        con.execute("INSERT OR REPLACE INTO importados VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (ticker, dados, arquivo, coluna, info["inicio"], info["fim"], info["pontos"], time.time()))
    return info


def obter(ticker: str) -> pd.Series | None:
    with _lock, _conectar() as con:
        l = con.execute("SELECT dados FROM importados WHERE ticker = ?", (ticker,)).fetchone()
    if not l:
        return None
    obj = json.loads(l[0])
    return pd.Series(obj["v"], index=pd.DatetimeIndex(obj["d"]), dtype=float)


def info(ticker: str) -> dict | None:
    with _lock, _conectar() as con:
        l = con.execute("SELECT ticker, arquivo, coluna, inicio, fim, pontos FROM importados WHERE ticker = ?",
                        (ticker,)).fetchone()
    return dict(zip(("ticker", "arquivo", "coluna", "inicio", "fim", "pontos"), l)) if l else None


def listar() -> list[dict]:
    with _lock, _conectar() as con:
        linhas = con.execute("SELECT ticker, arquivo, coluna, inicio, fim, pontos FROM importados ORDER BY ticker").fetchall()
    return [dict(zip(("ticker", "arquivo", "coluna", "inicio", "fim", "pontos"), l)) for l in linhas]


def remover(ticker: str) -> bool:
    with _lock, _conectar() as con:
        return con.execute("DELETE FROM importados WHERE ticker = ?", (ticker,)).rowcount > 0
