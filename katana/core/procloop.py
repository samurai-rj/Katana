"""Captura o som de UM programa (ou de tudo MENOS um programa) — "process loopback" do Windows 10 2004+.

É o jeito de separar o som do jogo do resto sem injetar nada no jogo (nada de "gancho": anti-cheat e
antivírus não gostam disso). O Windows entrega a cópia do som que aquele processo (e os filhos) toca.

Também acha "o jogo": o programa cuja janela em primeiro plano cobre o monitor inteiro (tela cheia
ou janela sem borda), tirando navegadores, Discord, o próprio Katana etc.
"""
from __future__ import annotations

import sys

sys.coinit_flags = 0          # COM multithread: o aviso de "ativado" chega em outra thread (antes de importar comtypes)

import ctypes  # noqa: E402
import os  # noqa: E402
from ctypes import POINTER, byref, c_uint32, c_uint64, c_void_p, wintypes  # noqa: E402

import comtypes  # noqa: E402
import numpy as np  # noqa: E402
from comtypes import COMMETHOD, GUID, HRESULT, IUnknown  # noqa: E402

SR = 48000
INCLUDE, EXCLUDE = 0, 1

_k32 = ctypes.windll.kernel32
_u32 = ctypes.windll.user32


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [("wFormatTag", wintypes.WORD), ("nChannels", wintypes.WORD), ("nSamplesPerSec", wintypes.DWORD),
                ("nAvgBytesPerSec", wintypes.DWORD), ("nBlockAlign", wintypes.WORD),
                ("wBitsPerSample", wintypes.WORD), ("cbSize", wintypes.WORD)]


class IAudioCaptureClient(IUnknown):
    _iid_ = GUID("{C8ADBD64-E71E-48a0-A4DE-185C395CD317}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetBuffer", (["out"], POINTER(c_void_p), "data"), (["out"], POINTER(c_uint32), "frames"),
                  (["out"], POINTER(wintypes.DWORD), "flags"), (["out"], POINTER(c_uint64), "devpos"),
                  (["out"], POINTER(c_uint64), "qpcpos")),
        COMMETHOD([], HRESULT, "ReleaseBuffer", (["in"], c_uint32, "frames")),
        COMMETHOD([], HRESULT, "GetNextPacketSize", (["out"], POINTER(c_uint32), "frames")),
    ]


class IAudioClient(IUnknown):
    _iid_ = GUID("{1CB9AD4C-DBFA-4c32-B178-C2F568A703B2}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Initialize", (["in"], wintypes.DWORD, "mode"), (["in"], wintypes.DWORD, "flags"),
                  (["in"], ctypes.c_longlong, "dur"), (["in"], ctypes.c_longlong, "period"),
                  (["in"], POINTER(WAVEFORMATEX), "fmt"), (["in"], c_void_p, "guid")),
        COMMETHOD([], HRESULT, "GetBufferSize", (["out"], POINTER(c_uint32), "n")),
        COMMETHOD([], HRESULT, "GetStreamLatency", (["out"], POINTER(ctypes.c_longlong), "l")),
        COMMETHOD([], HRESULT, "GetCurrentPadding", (["out"], POINTER(c_uint32), "n")),
        COMMETHOD([], HRESULT, "IsFormatSupported", (["in"], wintypes.DWORD, "m"), (["in"], c_void_p, "f"),
                  (["in"], c_void_p, "c")),
        COMMETHOD([], HRESULT, "GetMixFormat", (["out"], POINTER(c_void_p), "f")),
        COMMETHOD([], HRESULT, "GetDevicePeriod", (["out"], POINTER(ctypes.c_longlong), "a"),
                  (["out"], POINTER(ctypes.c_longlong), "b")),
        COMMETHOD([], HRESULT, "Start"),
        COMMETHOD([], HRESULT, "Stop"),
        COMMETHOD([], HRESULT, "Reset"),
        COMMETHOD([], HRESULT, "SetEventHandle", (["in"], wintypes.HANDLE, "h")),
        COMMETHOD([], HRESULT, "GetService", (["in"], POINTER(GUID), "iid"), (["out"], POINTER(c_void_p), "obj")),
    ]


class IActivateAudioInterfaceAsyncOperation(IUnknown):
    _iid_ = GUID("{72A22D78-CDE4-431D-B8CC-843A71199B6D}")
    _methods_ = [COMMETHOD([], HRESULT, "GetActivateResult", (["out"], POINTER(HRESULT), "hr"),
                           (["out"], POINTER(POINTER(IUnknown)), "iface"))]


class IActivateAudioInterfaceCompletionHandler(IUnknown):
    _iid_ = GUID("{41D949AB-9862-444A-80F6-C261334DA5EB}")
    _methods_ = [COMMETHOD([], HRESULT, "ActivateCompleted",
                           (["in"], POINTER(IActivateAudioInterfaceAsyncOperation), "op"))]


class IAgileObject(IUnknown):
    _iid_ = GUID("{94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90}")
    _methods_ = []


class _Handler(comtypes.COMObject):
    _com_interfaces_ = [IActivateAudioInterfaceCompletionHandler, IAgileObject]

    def __init__(self):
        super().__init__()
        self.done = _k32.CreateEventW(None, True, False, None)

    def ActivateCompleted(self, this, op):
        _k32.SetEvent(self.done)
        return 0


class _Params(ctypes.Structure):
    _fields_ = [("ActivationType", ctypes.c_int), ("TargetProcessId", wintypes.DWORD), ("Mode", ctypes.c_int)]


class _Blob(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.ULONG), ("pBlobData", c_void_p)]


class _PropVariant(ctypes.Structure):
    _fields_ = [("vt", wintypes.USHORT), ("r1", wintypes.WORD), ("r2", wintypes.WORD), ("r3", wintypes.WORD),
                ("blob", _Blob)]


class ProcessCapture:
    """Som de um processo (INCLUDE) ou de tudo menos ele (EXCLUDE), em float32 estéreo 48 kHz.
    read() devolve (amostras, instante_da_última_amostra_em_time.monotonic) ou (None, None)."""

    def __init__(self, pid: int, mode: int = INCLUDE) -> None:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        params = _Params(1, pid, mode)
        pv = _PropVariant(65, 0, 0, 0, _Blob(ctypes.sizeof(params), ctypes.cast(byref(params), c_void_p)))  # VT_BLOB
        h = _Handler()
        op = POINTER(IActivateAudioInterfaceAsyncOperation)()
        fn = ctypes.windll.mmdevapi.ActivateAudioInterfaceAsync
        fn.argtypes = [wintypes.LPCWSTR, POINTER(GUID), POINTER(_PropVariant), c_void_p, c_void_p]
        hr = fn("VAD\\Process_Loopback", byref(IAudioClient._iid_), byref(pv),
                h.QueryInterface(IActivateAudioInterfaceCompletionHandler), byref(op))
        if hr:
            raise OSError(f"ActivateAudioInterfaceAsync {hr & 0xffffffff:#x}")
        if _k32.WaitForSingleObject(h.done, 5000) != 0:
            raise OSError("ativação não respondeu")
        res, unk = op.GetActivateResult()
        if res:
            raise OSError(f"ativação falhou {res & 0xffffffff:#x}")
        self.ac = unk.QueryInterface(IAudioClient)
        fmt = WAVEFORMATEX(3, 2, SR, SR * 8, 8, 32, 0)          # IEEE float, estéreo: sem perder detalhe em som baixo
        self.ev = _k32.CreateEventW(None, False, False, None)
        LOOPBACK, EVENT, AUTOCONV, SRCQ = 0x00020000, 0x00040000, 0x80000000, 0x08000000
        self.ac.Initialize(0, LOOPBACK | EVENT | AUTOCONV | SRCQ, 2_000_000, 0, byref(fmt), None)
        self.ac.SetEventHandle(self.ev)
        self.cap = ctypes.cast(self.ac.GetService(byref(IAudioCaptureClient._iid_)), POINTER(IAudioCaptureClient))
        self.ac.Start()
        qf = ctypes.c_longlong()
        _k32.QueryPerformanceFrequency(byref(qf))
        self.qpc_freq = qf.value

    def read(self, wait_ms: int = 100):
        _k32.WaitForSingleObject(self.ev, wait_ms)
        chunks, t_end = [], None
        while self.cap.GetNextPacketSize():
            data, frames, flags, _, qpc = self.cap.GetBuffer()
            if frames:
                if flags & 0x2:                                   # AUDCLNT_BUFFERFLAGS_SILENT
                    x = np.zeros((frames, 2), np.float32)
                else:
                    x = np.ctypeslib.as_array(ctypes.cast(data, POINTER(ctypes.c_float)), (frames, 2)).copy()
                chunks.append(x)
                # qpc vem em unidades de 100 ns do relógio de alta precisão (o mesmo do time.monotonic)
                t_end = qpc * 1e-7 + frames / SR if qpc else None
            self.cap.ReleaseBuffer(frames)
        if chunks and t_end is None:
            import time
            t_end = time.monotonic()
        if not chunks:
            return None, None
        return np.vstack(chunks), t_end

    def close(self) -> None:
        try:
            self.ac.Stop()
        except Exception:
            pass


# ---------------------------------------------------------------- qual é o jogo
NOT_GAMES = {
    "explorer.exe", "searchhost.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe", "lockapp.exe",
    "msedge.exe", "chrome.exe", "firefox.exe", "opera.exe", "opera_gx.exe", "brave.exe", "vivaldi.exe",
    "discord.exe", "spotify.exe", "vlc.exe", "mpv.exe", "potplayermini64.exe", "wmplayer.exe", "applicationframehost.exe",
    "python.exe", "pythonw.exe", "katana.exe", "claude.exe", "code.exe", "obs64.exe", "medal.exe", "steamwebhelper.exe",
    "taskmgr.exe", "textinputhost.exe", "msedgewebview2.exe",
}


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


def _proc_name(pid: int) -> str:
    h = _k32.OpenProcess(0x1000, False, pid)                  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wintypes.DWORD(1024)
        if _k32.QueryFullProcessImageNameW(h, 0, buf, byref(n)):
            return os.path.basename(buf.value)
        return ""
    finally:
        _k32.CloseHandle(h)


def foreground_game() -> tuple[int, str] | None:
    """(pid, nome) do programa em primeiro plano se a janela dele cobre o monitor inteiro e não é navegador/Discord/etc."""
    hwnd = _u32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    _u32.GetWindowThreadProcessId(hwnd, byref(pid))
    if not pid.value or pid.value == os.getpid():
        return None
    name = _proc_name(pid.value)
    if not name or name.lower() in NOT_GAMES:
        return None
    style = _u32.GetWindowLongW(hwnd, -16)                    # GWL_STYLE
    if style & 0x00C00000 == 0x00C00000:                      # tem barra de título: janela comum maximizada, não jogo
        return None
    r = wintypes.RECT()
    if not _u32.GetWindowRect(hwnd, byref(r)):
        return None
    mon = _u32.MonitorFromWindow(hwnd, 2)                     # MONITOR_DEFAULTTONEAREST
    mi = _MONITORINFO()
    mi.cbSize = ctypes.sizeof(mi)
    if not _u32.GetMonitorInfoW(mon, byref(mi)):
        return None
    m = mi.rcMonitor
    covers = r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom
    return (pid.value, name) if covers else None


def alive(pid: int) -> bool:
    h = _k32.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        return bool(_k32.GetExitCodeProcess(h, byref(code))) and code.value == 259   # STILL_ACTIVE
    finally:
        _k32.CloseHandle(h)
