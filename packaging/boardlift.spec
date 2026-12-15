# pyinstaller --noconfirm packaging/boardlift.spec   ->  dist/Boardlift
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

root = Path(SPECPATH).parent
datas = [(str(root / "src/boardlift/web"), "boardlift/web"), (str(root / "LICENSE"), "."), (str(root / "THIRD_PARTY.md"), ".")]
binaries, hidden = [], collect_submodules("boardlift")
for pkg in ("imageio_ffmpeg", "onnxruntime", "webview", *(["winrt"] if sys.platform == "win32" else [])):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hidden += h
a = Analysis([str(root / "packaging/start.py")], pathex=[str(root / "src")], datas=datas, binaries=binaries, hiddenimports=hidden, excludes=["tkinter", "matplotlib", "scipy", "pandas", "IPython", "pytest", "playwright"])
pyz = PYZ(a.pure)
icon = str(root / "packaging/boardlift.ico")
exes = [EXE(pyz, a.scripts, exclude_binaries=True, name=name, console=console, icon=icon) for name, console in (("Boardlift", False), ("boardlift-cli", True))]
COLLECT(*exes, a.binaries, a.datas, name="Boardlift")
