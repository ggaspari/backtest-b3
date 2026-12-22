"""Versão local para Windows: sobe o servidor só neste computador e abre o app numa janela.

A janela usa o WebView2 (o motor do Edge, que já vem no Windows 11). Sem ele, o app abre no
navegador padrão. Fechar a janela encerra o servidor.

Modos especiais: `--yahoo-worker SÍMBOLO` (download isolado, chamado pelo próprio app) e
`--autoteste ARQUIVO` (abre, confere a página, grava o resultado e sai; usado no CI).
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path

NOME = "Backtest B3"
PORTA_PREFERIDA = 47286  # fixa, para as preferências guardadas na página valerem na próxima vez


def pasta_do_usuario() -> Path:
    base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
    return Path(base) / "BacktestB3"


def preparar_ambiente() -> Path:
    """Dados em %LOCALAPPDATA% (sobrevivem a atualizações do app) e registro em arquivo."""
    pasta = Path(os.environ.setdefault("DATA_DIR", str(pasta_do_usuario())))
    pasta.mkdir(parents=True, exist_ok=True)
    versao = Path(__file__).resolve().parent / "versao.txt"
    if versao.exists():
        os.environ.setdefault("APP_VERSION", versao.read_text(encoding="utf-8").strip())
    if sys.stdout is None or sys.stderr is None:  # executável sem console: não há onde escrever
        registro = open(pasta / "registro.log", "w", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or registro
        sys.stderr = sys.stderr or registro
    return pasta


def escolher_porta() -> int:
    for porta in (PORTA_PREFERIDA, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", porta))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("nenhuma porta local disponível")


def subir_servidor(porta: int):
    import uvicorn

    import server

    # 127.0.0.1: acessível só deste computador
    srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=porta, log_level="warning"))
    threading.Thread(target=srv.run, name="servidor", daemon=True).start()
    limite = time.time() + 60
    while time.time() < limite:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{porta}/healthz", timeout=2) as r:
                if r.status == 200:
                    return srv
        except OSError:
            time.sleep(0.2)
    raise RuntimeError("o servidor local não respondeu")


def tem_webview2() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    chave = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for raiz, caminho in ((winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\{chave}"),
                          (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\{chave}"),
                          (winreg.HKEY_CURRENT_USER, rf"Software\{chave}")):
        try:
            with winreg.OpenKey(raiz, caminho) as k:
                if winreg.QueryValueEx(k, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            continue
    return False


def mensagem(texto: str, erro: bool = False) -> None:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, texto, NOME, 0x10 if erro else 0x40)
    else:
        print(texto)


def abrir_janela(url: str, pasta: Path, ao_abrir=None) -> None:
    """Abre a janela e só retorna quando ela fecha."""
    import webview

    webview.settings["ALLOW_DOWNLOADS"] = True  # "Baixar PDF" e "Exportar CSV"
    janela = webview.create_window(NOME, url, width=1240, height=900, min_size=(420, 600), text_select=True)
    webview.start(ao_abrir, (janela,) if ao_abrir else None, gui="edgechromium", private_mode=False,
                  storage_path=str(pasta / "janela"))


def autoteste(url: str, pasta: Path, saida: Path) -> int:
    """Confere, na janela de verdade, que a página carregou e que o download isolado funciona."""
    import subprocess

    from dados import yahoo

    r: dict = {"webview2": tem_webview2(), "versao": os.environ.get("APP_VERSION"), "data_dir": str(pasta)}

    def verificar(janela):
        try:
            limite = time.time() + 60
            while time.time() < limite:
                r["pagina"] = janela.evaluate_js(
                    "JSON.stringify({titulo: document.title, plotly: typeof Plotly, versao: document.getElementById('versao')?.textContent,"
                    " comparativos: document.querySelectorAll('#comparativos input').length, motor: navigator.userAgent})")
                if r["pagina"] and json.loads(r["pagina"])["comparativos"] >= 6:
                    break
                time.sleep(1)
            r["pagina"] = json.loads(r["pagina"])
        except Exception:
            r["erro_janela"] = traceback.format_exc()
        finally:
            janela.destroy()

    try:
        w = subprocess.run(yahoo._comando_worker("PETR4.SA"), capture_output=True, text=True, timeout=90,
                           cwd=Path(yahoo.__file__).resolve().parents[1])
        r["worker"] = {"codigo": w.returncode, "pontos": len(json.loads(w.stdout)["d"]) if w.returncode == 0 else 0,
                       "erro": w.stderr[-1500:]}
    except Exception:
        r["worker"] = {"codigo": -1, "erro": traceback.format_exc()}
    try:
        abrir_janela(url, pasta, verificar)
    except Exception:
        r["erro_janela"] = traceback.format_exc()
    r["ok"] = r.get("pagina", {}).get("comparativos", 0) >= 6 and r["pagina"]["plotly"] == "object" \
        if isinstance(r.get("pagina"), dict) else False
    saida.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if r["ok"] else 1


def rodar_worker(simbolo: str) -> int:
    # no executável sem console o Python pode deixar stdout/stderr vazios mesmo com pipes ligados
    sys.stdout = sys.stdout or open(1, "w", encoding="utf-8", closefd=False)
    sys.stderr = sys.stderr or open(2, "w", encoding="utf-8", closefd=False)
    try:
        from dados.yahoo_worker import main as worker

        return worker(simbolo)
    except Exception:  # sem isto, o executável abriria uma caixa de erro e ficaria esperando
        traceback.print_exc()
        return 1


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == "--yahoo-worker":
        return rodar_worker(sys.argv[2])
    pasta = preparar_ambiente()
    try:
        porta = escolher_porta()
        srv = subir_servidor(porta)
        url = f"http://127.0.0.1:{porta}/"
        if len(sys.argv) == 3 and sys.argv[1] == "--autoteste":
            return autoteste(url, pasta, Path(sys.argv[2]))
        if tem_webview2():
            abrir_janela(url, pasta)
        else:
            import webbrowser

            webbrowser.open(url)
            mensagem(f"O {NOME} está aberto no seu navegador.\n\nClique em OK quando terminar, para encerrar o app.")
        srv.should_exit = True
        return 0
    except Exception as exc:
        traceback.print_exc()
        mensagem(f"Não foi possível abrir o {NOME}: {exc}\n\nDetalhes em {pasta / 'registro.log'}", erro=True)
        return 1


if __name__ == "__main__":
    codigo = main()
    for saida_padrao in (sys.stdout, sys.stderr):
        if saida_padrao is not None:
            saida_padrao.flush()
    os._exit(codigo)  # não espera downloads em segundo plano ao fechar a janela
