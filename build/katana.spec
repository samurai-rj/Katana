# Receita do PyInstaller para o Katana (modo pasta: abre mais rápido e o antivírus estranha menos
# do que o modo "arquivo único", que se descompacta numa pasta temporária a cada execução).
#
#   .venv\Scripts\pyinstaller build\katana.spec --noconfirm --distpath dist --workpath build\work
#
# Resultado: dist\Katana\Katana.exe (+ pasta _internal com as bibliotecas).
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
SITE = ROOT / ".venv" / "Lib" / "site-packages"

datas = [
    (str(ROOT / "ui"), "ui"),
    (str(ROOT / "assets"), "assets"),
    (str(SITE / "pyrnnoise" / "rnnoise.dll"), "rnnoise"),   # só a DLL: o pacote pyrnnoise não vai junto
    # FFmpeg dos Clipes (BtbN 8.1 LGPL, baixado à parte em vendor\ffmpeg): só o necessário + a licença
    (str(ROOT / "vendor" / "ffmpeg" / "bin" / "ffmpeg.exe"), "ffmpeg"),
    (str(ROOT / "vendor" / "ffmpeg" / "LICENSE.txt"), "ffmpeg"),
]
datas += collect_data_files("webview")      # JS que o pywebview injeta na página
datas += collect_data_files("soundcard")    # cabeçalhos .h que o soundcard lê em tempo de execução

hiddenimports = collect_submodules("katana") + ["webview.platforms.winforms", "clr", "pystray._win32"]

a = Analysis(
    [str(ROOT / "build" / "launcher.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "pyrnnoise", "audiolab", "av", "IPython", "pytest",
              "webview.platforms.qt", "webview.platforms.gtk", "webview.platforms.cef", "PyInstaller"],
    noarchive=False,
)
# bibliotecas de Mac/Linux que alguns pacotes trazem junto (ex.: libportaudio.dylib do sounddevice):
# nunca são usadas no Windows e fazem o VirusTotal marcar "contains-macho"
_foreign = (".dylib", ".so")
a.datas = [d for d in a.datas if not d[0].lower().endswith(_foreign) and ".so." not in d[0].lower()]
a.binaries = [b for b in a.binaries if not b[0].lower().endswith(_foreign)]

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Katana",
    icon=str(ROOT / "assets" / "katana.ico"),
    version=str(ROOT / "build" / "version.txt"),
    console=os.environ.get("KATANA_CONSOLE") == "1",   # app de bandeja: sem janela preta (1 = depuração)
    upx=False,              # UPX deixa antivírus desconfiado; não compensa
    disable_windowed_traceback=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Katana", upx=False)
