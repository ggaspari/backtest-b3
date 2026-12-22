# PyInstaller: gera dist/BacktestB3/ (pasta com o .exe). Uso: pyinstaller windows/backtest-b3.spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

raiz = Path(SPECPATH).parent
app = raiz / "app"
datas = [(str(app / "static"), "static"), (str(raiz / "windows" / "versao.txt"), "."),
         (str(raiz / "windows" / "LEIA-ME.txt"), ".")]
binaries, hiddenimports = [], collect_submodules("uvicorn")
hiddenimports += ["server", "dados.yahoo_worker", "openpyxl", "anthropic"]
for pacote in ("yfinance", "curl_cffi", "webview", "tzdata"):
    d, b, h = collect_all(pacote)
    datas += d; binaries += b; hiddenimports += h

a = Analysis([str(app / "desktop.py")], pathex=[str(app)], datas=datas, binaries=binaries, hiddenimports=hiddenimports,
             excludes=["tkinter", "matplotlib", "pytest", "PyQt5", "PyQt6", "PySide2", "PySide6", "gi"])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="BacktestB3", console=False, upx=False,
          icon=str(raiz / "windows" / "icone.ico"))
COLLECT(exe, a.binaries, a.datas, name="BacktestB3", upx=False)
