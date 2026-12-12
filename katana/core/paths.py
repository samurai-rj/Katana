"""Onde o Katana guarda cada coisa.

- Código e interface: ao lado do programa (ou dentro do .exe, quando empacotado).
- Dados do usuário (config, logs): %APPDATA%\\Katana, ou KATANA_DATA se definido (usado em testes).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
ROOT = Path(getattr(sys, "_MEIPASS", "")) if FROZEN else Path(__file__).resolve().parents[2]
UI = ROOT / "ui"
ASSETS = ROOT / "assets"

DATA = Path(os.environ.get("KATANA_DATA") or Path(os.environ["APPDATA"]) / "Katana")
LOGS = DATA / "logs"
CONFIG = DATA / "config.json"

STARTUP_DIR = Path(os.environ.get("KATANA_STARTUP_DIR")
                   or Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup")
STARTUP_LNK = STARTUP_DIR / "Katana.lnk"

# Replays salvos. Fora de Documentos/Música/Vídeos de propósito: com o "Acesso controlado a pastas"
# do Defender ligado, essas pastas bloqueiam programas novos (e não desligamos proteção nenhuma).
REPLAYS = Path(os.environ.get("KATANA_REPLAYS") or Path(os.environ["USERPROFILE"]) / "Katana Replays")


def ensure_dirs() -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
