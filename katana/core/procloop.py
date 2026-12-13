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


class _Capture:
    """Leitura comum: float32 estéreo 48 kHz, com o horário que o Windows informa para cada pacote.
    read() devolve (amostras, instante_da_última_amostra_em_time.monotonic) ou (None, None)."""

    _corr: float | None = None

    def _setup(self, ac, loopback: bool) -> None:
        self.ac = ac
        fmt = WAVEFORMATEX(3, 2, SR, SR * 8, 8, 32, 0)          # IEEE float, estéreo: sem perder detalhe em som baixo
        self.ev = _k32.CreateEventW(None, False, False, None)
        LOOPBACK, EVENT, AUTOCONV, SRCQ = 0x00020000, 0x00040000, 0x80000000, 0x08000000
        self.ac.Initialize(0, (LOOPBACK if loopback else 0) | EVENT | AUTOCONV | SRCQ, 2_000_000, 0, byref(fmt), None)
        self.ac.SetEventHandle(self.ev)
        self.cap = ctypes.cast(self.ac.GetService(byref(IAudioCaptureClient._iid_)), POINTER(IAudioCaptureClient))
        self.ac.Start()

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
        import time
        if chunks and t_end is None:
            t_end = time.monotonic()
        if not chunks:
            return None, None
        # alguns drivers (ex.: fone USB com Xear) mandam o horário com lixo na parte alta: um deslocamento fixo de
        # um múltiplo exato de 2^32 unidades (~429 s cada). Tira esse múltiplo e o horário fica certo. Se o
        # deslocamento for outro, ancora pelo pacote mais "em dia" (perde só a latência do driver, uns ms)
        if self._corr is None:
            d = t_end - time.monotonic()
            if abs(d) > 1.0:
                k = round(d * 1e7 / 2**32)
                exact = abs(d * 1e7 - k * 2**32) < 1e6
                self._corr = (k * 2**32 * 1e-7, exact)
        if self._corr is not None:
            c, exact = self._corr
            if not exact:
                c = max(c, t_end - time.monotonic())
                self._corr = (c, False)
            t_end -= c
        return np.vstack(chunks), t_end

    def close(self) -> None:
        try:
            self.ac.Stop()
        except Exception:
            pass


class EndpointCapture(_Capture):
    """Som de um dispositivo inteiro com o horário do Windows: o que a saída padrão toca (loopback=True) ou o
    microfone (loopback=False; name = parte do nome, "" = o padrão). Diferente da captura comum, que anota a
    hora em que o pedaço CHEGA (escorrega quando o Windows atrasa ou perde pedaços)."""

    def __init__(self, loopback: bool, name: str = "") -> None:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities
        en = AudioUtilities.GetDeviceEnumerator()
        flow = 0 if loopback else 1                              # eRender / eCapture
        dev = None
        if name:
            col = en.EnumAudioEndpoints(flow, 1)
            for i in range(col.GetCount()):
                d = col.Item(i)
                fn = AudioUtilities.CreateDevice(d).FriendlyName or ""
                if fn == name or name.lower() in fn.lower():
                    dev = d
                    break
        if dev is None:
            dev = en.GetDefaultAudioEndpoint(flow, 0)
            if not loopback and "cable" in (AudioUtilities.CreateDevice(dev).FriendlyName or "").lower():
                col = en.EnumAudioEndpoints(flow, 1)        # o padrão é o cabo virtual: pega o 1º mic de verdade
                for i in range(col.GetCount()):
                    d = col.Item(i)
                    if "cable" not in (AudioUtilities.CreateDevice(d).FriendlyName or "").lower():
                        dev = d
                        break
        self.dev_id = dev.GetId()
        self.name = AudioUtilities.CreateDevice(dev).FriendlyName or ""
        ac = dev.Activate(IAudioClient._iid_, CLSCTX_ALL, None).QueryInterface(IAudioClient)
        self._setup(ac, loopback)

    @staticmethod
    def default_id(loopback: bool) -> str:
        from pycaw.pycaw import AudioUtilities
        return AudioUtilities.GetDeviceEnumerator().GetDefaultAudioEndpoint(0 if loopback else 1, 0).GetId()


class ProcessCapture(_Capture):
    """Som de um processo (INCLUDE) ou de tudo menos ele (EXCLUDE), em float32 estéreo 48 kHz."""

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
        self._setup(unk.QueryInterface(IAudioClient), True)


# ---------------------------------------------------------------- qual é o jogo
NOT_GAMES = {
    "explorer.exe", "searchhost.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe", "lockapp.exe",
    "msedge.exe", "chrome.exe", "firefox.exe", "opera.exe", "opera_gx.exe", "brave.exe", "vivaldi.exe",
    "discord.exe", "spotify.exe", "vlc.exe", "mpv.exe", "potplayermini64.exe", "wmplayer.exe", "applicationframehost.exe",
    "python.exe", "pythonw.exe", "katana.exe", "claude.exe", "code.exe", "obs64.exe", "medal.exe", "steamwebhelper.exe",
    "taskmgr.exe", "textinputhost.exe", "msedgewebview2.exe", "nvidia overlay.exe", "gamebar.exe",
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


def fullscreen_games() -> list[tuple[int, str]]:
    """Jogos em tela cheia abertos AGORA, mesmo que outro programa esteja na frente (ex.: você foi para o Discord).
    Mesma regra do foreground_game (cobre o monitor inteiro, sem barra de título, fora da lista NOT_GAMES), mais:
    visível, não minimizada, não escondida pelo Windows (cloaked) e não é janela de ferramenta (overlays)."""
    found: list[tuple[int, str]] = []
    me = os.getpid()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        try:
            if not _u32.IsWindowVisible(hwnd) or _u32.IsIconic(hwnd):
                return True
            if _u32.GetWindowLongW(hwnd, -20) & 0x80:                    # WS_EX_TOOLWINDOW
                return True
            style = _u32.GetWindowLongW(hwnd, -16)
            if style & 0x00C00000 == 0x00C00000:
                return True
            cloaked = ctypes.c_int(0)
            ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, byref(cloaked), 4)   # DWMWA_CLOAKED
            if cloaked.value:
                return True
            r = wintypes.RECT()
            if not _u32.GetWindowRect(hwnd, byref(r)):
                return True
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(mi)
            if not _u32.GetMonitorInfoW(_u32.MonitorFromWindow(hwnd, 2), byref(mi)):
                return True
            m = mi.rcMonitor
            if not (r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom):
                return True
            pid = wintypes.DWORD()
            _u32.GetWindowThreadProcessId(hwnd, byref(pid))
            if not pid.value or pid.value == me:
                return True
            name = _proc_name(pid.value)
            if name and name.lower() not in NOT_GAMES and (pid.value, name) not in found:
                found.append((pid.value, name))
        except Exception:  # noqa: BLE001
            pass
        return True

    _u32.EnumWindows(each, 0)
    return found


DISCORDS = {"discord.exe", "discordptb.exe", "discordcanary.exe"}


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]


_k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_k32.Process32FirstW.argtypes = [wintypes.HANDLE, POINTER(PROCESSENTRY32W)]
_k32.Process32NextW.argtypes = [wintypes.HANDLE, POINTER(PROCESSENTRY32W)]


def snapshot() -> dict[int, tuple[int, str]]:
    """pid -> (pid do pai, nome) de TODOS os processos, numa chamada só do Windows (poucos ms). Perguntar
    processo por processo (psutil) custava ~1 s de CPU a cada volta do vigia."""
    h = _k32.CreateToolhelp32Snapshot(0x2, 0)                 # TH32CS_SNAPPROCESS
    if not h or h == wintypes.HANDLE(-1).value:
        return {}
    out = {}
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = _k32.Process32FirstW(h, byref(e))
        while ok:
            out[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile)
            ok = _k32.Process32NextW(h, byref(e))
    finally:
        _k32.CloseHandle(h)
    return out


def discord_root(snap: dict | None = None) -> int:
    """pid do Discord "principal" (o pai de todos os processos dele), ou 0 se não estiver aberto."""
    snap = snapshot() if snap is None else snap
    found = {pid: ppid for pid, (ppid, name) in snap.items() if name.lower() in DISCORDS}
    roots = [pid for pid, ppid in found.items() if ppid not in found]
    return min(roots) if roots else 0


def ancestors(pid: int, limit: int = 12, snap: dict | None = None) -> list[int]:
    snap = snapshot() if snap is None else snap
    out = []
    for _ in range(limit):
        e = snap.get(pid)
        if not e or not e[0] or e[0] == pid or e[0] in out:
            break
        pid = e[0]
        if pid not in snap:                                    # pai já fechou (o número pode ter sido reusado)
            break
        out.append(pid)
    return out


def children(pid: int, snap: dict | None = None) -> set[int]:
    """Todos os descendentes de pid."""
    snap = snapshot() if snap is None else snap
    kids: dict[int, list[int]] = {}
    for p, (pp, _) in snap.items():
        kids.setdefault(pp, []).append(p)
    out, todo = set(), [pid]
    while todo:
        for k in kids.get(todo.pop(), []):
            if k not in out and k != pid:
                out.add(k)
                todo.append(k)
    return out


VIRTUAL = ("cable", "vb-audio", "voicemeeter", "voicemod", "virtual")


_outs: dict = {"t": 0.0, "list": []}       # saídas ativas (gerenciador de sessões, é virtual?), refeito a cada 20 s


def _outputs() -> list:
    import time
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioSessionManager2
    if time.monotonic() - _outs["t"] < 20 and _outs["list"]:
        return _outs["list"]
    found = []
    col = AudioUtilities.GetDeviceEnumerator().EnumAudioEndpoints(0, 1)      # saídas ativas
    for i in range(col.GetCount()):
        try:
            dev = col.Item(i)
            name = (AudioUtilities.CreateDevice(dev).FriendlyName or "").lower()
            mgr = dev.Activate(IAudioSessionManager2._iid_, CLSCTX_ALL, None).QueryInterface(IAudioSessionManager2)
            found.append((mgr, any(v in name for v in VIRTUAL)))
        except Exception:  # noqa: BLE001
            continue
    _outs.update(t=time.monotonic(), list=found)
    return found


def audio_pids(playing_only: bool = False) -> tuple[set[int], set[int]]:
    """(programas com som em saídas de verdade, programas com som em cabos virtuais).
    playing_only: só quem está TOCANDO agora (sessão ativa), não quem só tem o som aberto e parado.

    O Windows entrega à captura por programa o som do programa em QUALQUER saída. Quem manda som para um cabo
    virtual (StreamDeck, Microfone Limpo, Voicemeeter...) está mandando a SUA voz para o Discord: esses ficam
    de fora, senão a sua voz entraria duas vezes no clipe."""
    from pycaw.pycaw import IAudioSessionControl2
    real, virt = set(), set()
    for mgr, is_virtual in _outputs():
        try:
            se = mgr.GetSessionEnumerator()
            for j in range(se.GetCount()):
                ctl = se.GetSession(j).QueryInterface(IAudioSessionControl2)
                pid = ctl.GetProcessId()
                if not pid:
                    continue
                # cabo virtual conta mesmo parado: é a voz da pessoa, nunca entra em "outros"
                if playing_only and not is_virtual and ctl.GetState() != 1:      # AudioSessionStateActive
                    continue
                (virt if is_virtual else real).add(int(pid))
        except Exception:  # noqa: BLE001
            _outs["t"] = 0.0                                   # saída sumiu: refaz a lista na próxima
            continue
    return real, virt


def alive(pid: int) -> bool:
    h = _k32.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        return bool(_k32.GetExitCodeProcess(h, byref(code))) and code.value == 259   # STILL_ACTIVE
    finally:
        _k32.CloseHandle(h)
