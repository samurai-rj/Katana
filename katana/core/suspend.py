"""Pausar e retomar programas (o "suspender processo" do Windows): o programa congela onde está e volta de onde
parou. Não fecha nada e não perde nada; enquanto pausado ele não usa CPU nem GPU (a memória continua reservada).

Só funciona com programas da sua conta: os do Windows e os abertos como administrador o Windows não deixa pausar
(e o Katana não pede administrador).
"""
from __future__ import annotations

import ctypes
import logging
import os
from ctypes import wintypes

log = logging.getLogger("katana.suspend")

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_nt = ctypes.WinDLL("ntdll")
_k32.OpenProcess.restype = wintypes.HANDLE
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_nt.NtSuspendProcess.argtypes = [wintypes.HANDLE]
_nt.NtResumeProcess.argtypes = [wintypes.HANDLE]
_nt.NtSuspendProcess.restype = ctypes.c_long
_nt.NtResumeProcess.restype = ctypes.c_long

PROCESS_SUSPEND_RESUME = 0x0800

# nunca pausar: o Windows, o som, a tela, a segurança (pausar isso trava o PC ou o som)
NEVER = {
    "system", "registry", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe",
    "svchost.exe", "dwm.exe", "explorer.exe", "audiodg.exe", "fontdrvhost.exe", "sihost.exe", "ctfmon.exe",
    "taskhostw.exe", "runtimebroker.exe", "searchhost.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe",
    "textinputhost.exe", "msmpeng.exe", "nissrv.exe", "securityhealthsystray.exe", "securityhealthservice.exe",
    "conhost.exe", "dllhost.exe", "taskmgr.exe", "lockapp.exe", "applicationframehost.exe", "spoolsv.exe",
    "katana.exe", "python.exe", "pythonw.exe", "msedgewebview2.exe", "ffmpeg.exe", "nvcontainer.exe",
    "nvidia overlay.exe", "nvdisplay.container.exe", "rtkauduservice64.exe", "wudfhost.exe", "smartscreen.exe",
}

# pode pausar, mas avisa o que acontece
WARN = {
    "discord.exe": "a call do Discord cai e você some do canal enquanto estiver pausado",
    "discordptb.exe": "a call do Discord cai enquanto estiver pausado",
    "discordcanary.exe": "a call do Discord cai enquanto estiver pausado",
    "ts3client_win64.exe": "você sai da call do TeamSpeak enquanto estiver pausado",
    "teamspeak.exe": "você sai da call do TeamSpeak enquanto estiver pausado",
    "mumble.exe": "você sai da call do Mumble enquanto estiver pausado",
    "obs64.exe": "o OBS para de gravar e de transmitir enquanto estiver pausado",
    "steam.exe": "alguns jogos precisam da Steam funcionando; o jogo pode reclamar",
    "epicgameslauncher.exe": "alguns jogos precisam da Epic funcionando; o jogo pode reclamar",
    "spotify.exe": "a música para enquanto estiver pausado",
}


def blocked(exe: str, path: str = "") -> str:
    """Motivo para nunca pausar este programa ("" = pode)."""
    n = exe.lower()
    if n in NEVER:
        return "programa do Windows ou do próprio Katana"
    windir = os.environ.get("SystemRoot", r"C:\Windows").lower()
    if path and path.lower().startswith(windir + "\\"):
        return "programa do Windows"
    return ""


def _do(fn, pid: int) -> None:
    h = _k32.OpenProcess(PROCESS_SUSPEND_RESUME, False, pid)
    if not h:
        err = ctypes.get_last_error()
        if err == 5:
            raise PermissionError("o Windows não deixa (programa de administrador ou do sistema)")
        raise OSError(err, "não abriu o processo")
    try:
        st = fn(h)
        if st != 0:
            raise OSError(st, f"o Windows recusou (0x{st & 0xFFFFFFFF:08x})")
    finally:
        _k32.CloseHandle(h)


def suspend(pid: int) -> None:
    _do(_nt.NtSuspendProcess, pid)


def resume(pid: int) -> None:
    _do(_nt.NtResumeProcess, pid)
