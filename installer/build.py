"""Gera dist\\Katana-Setup-vX.Y.Z.exe a partir de um build do PyInstaller.

    .venv\\Scripts\\python.exe installer\\build.py                 (usa dist\\vXYZ\\Katana da versão atual)
    .venv\\Scripts\\python.exe installer\\build.py dist\\v050\\Katana

Precisa de:
- Inno Setup 7 em tools\\InnoSetup7 (jrsoftware.org; uso gratuito em programa não comercial);
- VB-Cable em vendor\\vbcable\\pack46 (VBCABLE_Driver_Pack46.zip de vb-audio.com, extraído sem mudar nada).
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ISCC = ROOT / "tools" / "InnoSetup7" / "ISCC.exe"
VB = ROOT / "vendor" / "vbcable"
VB_ZIP_SHA = "bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90"  # Pack46, conferido em 13/12/2026


def main() -> int:
    ver = re.search(r'__version__ = "([^"]+)"', (ROOT / "katana" / "__init__.py").read_text(encoding="utf-8"))[1]
    src = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "dist" / ("v" + ver.replace(".", "")) / "Katana"
    if not (src / "Katana.exe").exists():
        sys.exit(f"Não achei {src}\\Katana.exe. Gere o build antes (pyinstaller build\\katana.spec ...).")
    if not ISCC.exists():
        sys.exit(f"Falta o Inno Setup 7 em {ISCC.parent}")

    # o VB-Cable vai do jeito que a VB-Audio publica: o .zip confere e o que foi extraído é igual a ele
    zp = VB / "VBCABLE_Driver_Pack46.zip"
    if hashlib.sha256(zp.read_bytes()).hexdigest() != VB_ZIP_SHA:
        sys.exit("VBCABLE_Driver_Pack46.zip não é o arquivo conferido (SHA-256 diferente)")
    with zipfile.ZipFile(zp) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            f = VB / "pack46" / info.filename
            if not f.exists() or f.read_bytes() != z.read(info):
                sys.exit(f"vendor\\vbcable\\pack46 difere do zip oficial em {info.filename}")

    r = subprocess.run([str(ISCC), "/Q", f"/DAppVer={ver}", f"/DSrc={src}", str(ROOT / "installer" / "katana.iss")])
    if r.returncode:
        return r.returncode
    out = ROOT / "dist" / f"Katana-Setup-v{ver}.exe"
    print(f"{out}  {out.stat().st_size / 2**20:.1f} MB  sha256 {hashlib.sha256(out.read_bytes()).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
