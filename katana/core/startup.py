"""Iniciar com o Windows: atalho na pasta Inicializar (sem registro, sem tarefa agendada, sem admin)."""
from __future__ import annotations

import sys

from . import paths


def is_enabled() -> bool:
    return paths.STARTUP_LNK.exists()


def _target() -> tuple[str, str, str]:
    """(programa, argumentos, pasta de trabalho) que abrem o Katana escondido na bandeja."""
    if paths.FROZEN:
        exe = sys.executable
        return exe, "--tray", str(paths.ROOT.parent if paths.ROOT.name == "_internal" else paths.ROOT)
    pyw = paths.ROOT / ".venv" / "Scripts" / "pythonw.exe"
    return str(pyw), "-m katana --tray", str(paths.ROOT)


def set_enabled(on: bool) -> None:
    if not on:
        paths.STARTUP_LNK.unlink(missing_ok=True)
        return
    import win32com.client  # COM direto: sem abrir PowerShell escondido

    target, args, workdir = _target()
    paths.STARTUP_DIR.mkdir(parents=True, exist_ok=True)
    shell = win32com.client.Dispatch("WScript.Shell")
    lnk = shell.CreateShortcut(str(paths.STARTUP_LNK))
    lnk.TargetPath = target
    lnk.Arguments = args
    lnk.WorkingDirectory = workdir
    ico = paths.ASSETS / "katana.ico"
    if ico.exists():
        lnk.IconLocation = str(ico)
    lnk.Description = "Katana"
    lnk.Save()
