"""Baixa um símbolo do Yahoo e imprime a série em JSON (rodado em subprocesso).

Saída: 0 = ok, 3 = símbolo sem dados, outro = erro.
"""
import json
import sys

from dados.yahoo import TickerSemDados, baixar_direto


def main(simbolo: str) -> int:
    try:
        serie = baixar_direto(simbolo)
    except TickerSemDados:
        return 3
    json.dump({"d": [d.strftime("%Y-%m-%d") for d in serie.index], "v": serie.tolist()}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
