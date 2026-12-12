"""Gera assets/katana.ico e assets/katana.png a partir do desenho em katana/core/brand.py.

Rode com:  .venv\\Scripts\\python.exe tools\\make_icon.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from katana.core import brand  # noqa: E402

out = ROOT / "assets"
out.mkdir(exist_ok=True)
brand.save_ico(out / "katana.ico")
brand.icon(256).save(out / "katana.png")
print("ok:", out / "katana.ico")
