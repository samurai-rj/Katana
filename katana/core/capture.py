"""O que os Clipes gravam: um monitor inteiro, só a janela do jogo, ou uma janela escolhida.

- Monitor: `ddagrab` (Desktop Duplication), como sempre foi. Ele numera as telas pela placa de vídeo principal
  (output_idx), que nem sempre é a ordem do Windows; por isso perguntamos ao DXGI qual número é cada monitor.
  Uma tela ligada em outra placa (notebook com duas) vai pelo `gfxcapture` com o HMONITOR.
- Janela: `gfxcapture` (Windows Graphics Capture) pelo HWND. O vídeo sai SEMPRE do tamanho do monitor onde a
  janela está (com faixas pretas se a proporção for outra): assim trocar entre a janela e a tela não muda a
  resolução, e o clipe não é cortado na troca.
- Imagem parada ("freeze"): o Windows só entrega quadro da janela quando ela muda, e nenhum com ela minimizada
  (jogo em tela cheia no Alt+Tab). Aí a gravação segue com a última imagem do jogo repetida (`movie` + `loop`,
  ~2% de um núcleo), em vez de mostrar a área de trabalho: o jogo continua sendo o vídeo, e o som não para.

Os monitores são guardados pelo nome do Windows (\\\\.\\DISPLAY2), que não muda quando a ordem muda.
"""
from __future__ import annotations

import ctypes
import logging
import os
from ctypes import wintypes
from dataclasses import dataclass

log = logging.getLogger("katana.capture")

H = ctypes.c_void_p


@dataclass
class Monitor:
    device: str            # \\.\DISPLAY1
    w: int
    h: int
    x: int
    y: int
    primary: bool
    hmon: int
    dxgi: int              # output_idx do ddagrab (-1: não está na placa principal)
    num: int = 0           # 1, 2... para mostrar


@dataclass
class Window:
    hwnd: int
    pid: int
    exe: str
    title: str
    area: int
    minimized: bool = False


# ---------------------------------------------------------------- APIs com os tipos certos (64 bits)
_u = None


def _user32():
    global _u
    if _u:
        return _u
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.EnumDisplayMonitors.argtypes = [H, H, H, wintypes.LPARAM]
    u.GetMonitorInfoW.argtypes = [H, H]
    u.EnumWindows.argtypes = [H, wintypes.LPARAM]
    u.IsWindowVisible.argtypes = [H]
    u.IsIconic.argtypes = [H]
    u.GetForegroundWindow.restype = H
    u.IsWindow.argtypes = [H]
    u.GetWindow.argtypes, u.GetWindow.restype = [H, wintypes.UINT], H
    u.GetWindowTextLengthW.argtypes = [H]
    u.GetWindowTextW.argtypes = [H, wintypes.LPWSTR, ctypes.c_int]
    u.GetWindowThreadProcessId.argtypes = [H, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowLongPtrW.argtypes, u.GetWindowLongPtrW.restype = [H, ctypes.c_int], ctypes.c_ssize_t
    u.GetWindowRect.argtypes = [H, ctypes.POINTER(wintypes.RECT)]
    u.MonitorFromWindow.argtypes, u.MonitorFromWindow.restype = [H, wintypes.DWORD], H
    _u = u
    return u


class _MI(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD), ("szDevice", wintypes.WCHAR * 32)]


class _OUTDESC(ctypes.Structure):
    _fields_ = [("DeviceName", wintypes.WCHAR * 32), ("DesktopCoordinates", wintypes.RECT),
                ("AttachedToDesktop", wintypes.BOOL), ("Rotation", ctypes.c_uint), ("Monitor", H)]


class _GUID(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]


_IID_FACTORY1 = (0x770AAE78, 0xF26F, 0x4DBA, (0xA8, 0x29, 0x25, 0x3C, 0x83, 0xD1, 0xB3, 0x87))


def _vcall(obj: H, idx: int, argtypes: list, *args) -> int:
    """Chama o método idx da tabela COM de obj (HRESULT/ULONG como inteiro)."""
    vt = ctypes.cast(ctypes.cast(obj, ctypes.POINTER(H))[0], ctypes.POINTER(H))
    return ctypes.WINFUNCTYPE(ctypes.c_long, H, *argtypes)(vt[idx])(obj, *args)


def _dxgi() -> list[tuple[int, int, str, tuple[int, int, int, int]]]:
    """(placa, saída, nome do monitor, (x, y, w, h) em pixels reais) de cada tela, pelo DXGI.
    O ddagrab usa a placa 0: o número da saída nela é o output_idx."""
    out = []
    try:
        dxgi = ctypes.WinDLL("dxgi")
        dxgi.CreateDXGIFactory1.argtypes = [ctypes.POINTER(_GUID), ctypes.POINTER(H)]
        a_, b_, c_, d_ = _IID_FACTORY1
        iid = _GUID(a_, b_, c_, (ctypes.c_ubyte * 8)(*d_))
        fac = H()
        if dxgi.CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(fac)) != 0 or not fac.value:
            return out
        PH = ctypes.POINTER(H)
        try:
            for ai in range(8):
                ad = H()
                if _vcall(fac, 12, [ctypes.c_uint, PH], ai, ctypes.byref(ad)) != 0:      # EnumAdapters1
                    break
                try:
                    for oi in range(16):
                        o = H()
                        if _vcall(ad, 7, [ctypes.c_uint, PH], oi, ctypes.byref(o)) != 0:  # EnumOutputs
                            break
                        d = _OUTDESC()
                        _vcall(o, 7, [ctypes.POINTER(_OUTDESC)], ctypes.byref(d))         # GetDesc
                        _vcall(o, 2, [])                                                  # Release
                        r = d.DesktopCoordinates
                        out.append((ai, oi, d.DeviceName, (r.left, r.top, r.right - r.left, r.bottom - r.top)))
                finally:
                    _vcall(ad, 2, [])
        finally:
            _vcall(fac, 2, [])
    except Exception:  # noqa: BLE001
        log.debug("DXGI", exc_info=True)
    return out


def monitors() -> list[Monitor]:
    """Os monitores ligados, o principal primeiro e depois da esquerda para a direita. Tamanhos em pixels reais."""
    u = _user32()
    found: list[Monitor] = []
    dx_all = _dxgi()
    dx = {name: oi for ai, oi, name, _ in dx_all if ai == 0}
    real = {}
    for _ai, _oi, name, rc in dx_all:
        real.setdefault(name, rc)
    P = ctypes.WINFUNCTYPE(wintypes.BOOL, H, H, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def cb(hm, _dc, _r, _l):
        mi = _MI()
        mi.cbSize = ctypes.sizeof(_MI)
        if u.GetMonitorInfoW(hm, ctypes.byref(mi)):
            r = mi.rcMonitor
            found.append(Monitor(mi.szDevice, r.right - r.left, r.bottom - r.top, r.left, r.top,
                                 bool(mi.dwFlags & 1), int(hm or 0), dx.get(mi.szDevice, -1)))
        return True

    # o rect do Windows pode vir escalado (processo sem DPI): as medidas do DXGI são as reais
    u.EnumDisplayMonitors(None, None, ctypes.cast(P(cb), H), 0)
    for m in found:
        if m.device in real:
            m.x, m.y, m.w, m.h = real[m.device]
    found.sort(key=lambda m: (not m.primary, m.x, m.y))
    for i, m in enumerate(found, 1):
        m.num = i
    return found


def monitor_label(m: Monitor) -> str:
    return f"Monitor {m.num}{' (principal)' if m.primary else ''} · {m.w}x{m.h}"


def pick_monitor(device: str, mons: list[Monitor] | None = None) -> Monitor | None:
    """O monitor guardado; se ele não estiver ligado, o principal."""
    mons = mons if mons is not None else monitors()
    return next((m for m in mons if m.device == device), None) or next((m for m in mons if m.primary), None) or \
        (mons[0] if mons else None)


# ---------------------------------------------------------------- janelas
_SKIP_EXE = {"explorer.exe", "textinputhost.exe", "shellexperiencehost.exe", "searchhost.exe",
             "startmenuexperiencehost.exe", "applicationframehost.exe", "systemsettings.exe", "lockapp.exe",
             "katana.exe"}


_names: dict[int, str] = {}


def _exe_of(pid: int) -> str:
    """Nome do .exe do processo (guardado: a lista de janelas é conferida a cada segundo)."""
    if pid in _names:
        return _names[pid]
    try:
        import psutil
        name = psutil.Process(pid).name()
    except Exception:  # noqa: BLE001
        name = ""
    if len(_names) > 400:
        _names.clear()
    _names[pid] = name
    return name


def windows(include_minimized: bool = True) -> list[Window]:
    """Janelas de programas abertas (visíveis, com título, que aparecem na barra de tarefas). Sem o Katana."""
    u = _user32()
    me = os.getpid()
    out: list[Window] = []
    P = ctypes.WINFUNCTYPE(wintypes.BOOL, H, wintypes.LPARAM)

    def cb(hwnd, _l):
        try:
            if not u.IsWindowVisible(hwnd) or u.GetWindow(hwnd, 4):            # GW_OWNER: janelas filhas/diálogos
                return True
            ex = u.GetWindowLongPtrW(hwnd, -20)                               # GWL_EXSTYLE
            if ex & 0x80 and not ex & 0x40000:                                # TOOLWINDOW sem APPWINDOW
                return True
            if not include_minimized and u.IsIconic(hwnd):
                return True
            n = u.GetWindowTextLengthW(hwnd)
            if n <= 0:
                return True
            buf = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(hwnd, buf, n + 1)
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == me:
                return True
            exe = _exe_of(pid.value)
            if not exe or exe.lower() in _SKIP_EXE:
                return True
            r = wintypes.RECT()
            u.GetWindowRect(hwnd, ctypes.byref(r))
            area = max(0, r.right - r.left) * max(0, r.bottom - r.top)
            if area < 200 * 150 and not u.IsIconic(hwnd):                     # janelinhas escondidas
                return True
            out.append(Window(int(hwnd), pid.value, exe, buf.value, area, bool(u.IsIconic(hwnd))))
        except Exception:  # noqa: BLE001
            pass
        return True

    u.EnumWindows(ctypes.cast(P(cb), H), 0)
    return out


def find_window(exe: str) -> Window | None:
    """A janela principal do programa exe: a maior aberta; se todas estiverem minimizadas, uma delas
    (minimized=True). None se o programa não tiver janela."""
    if not exe:
        return None
    low = exe.lower()
    got = [w for w in windows() if w.exe.lower() == low]
    shown = [w for w in got if not w.minimized]
    if shown:
        return max(shown, key=lambda w: w.area)
    return got[0] if got else None


def foreground(hwnd: int) -> bool:
    return int(_user32().GetForegroundWindow() or 0) == int(hwnd)


def window_monitor(hwnd: int, mons: list[Monitor]) -> Monitor | None:
    hm = int(_user32().MonitorFromWindow(hwnd, 2) or 0)                       # MONITOR_DEFAULTTONEAREST
    return next((m for m in mons if m.hmon == hm), None)


def alive(hwnd: int) -> bool:
    u = _user32()
    return bool(u.IsWindow(hwnd) and u.IsWindowVisible(hwnd) and not u.IsIconic(hwnd))


# ---------------------------------------------------------------- a fonte do FFmpeg
@dataclass
class Target:
    kind: str              # "monitor" | "window" | "freeze" (última imagem da janela, repetida)
    label: str             # para mostrar ("Monitor 1", "GTA V")
    src: str               # filtro lavfi (sem o carimbo de horário)
    key: str               # identifica a escolha: trocar de key = recomeçar a gravação
    hwnd: int = 0
    minimized: bool = False
    w: int = 0             # tamanho do vídeo
    h: int = 0
    why: str = ""          # freeze: "min" (minimizada) | "stall" (parou de mandar quadros)
    fg: bool = False       # freeze por "stall": a janela estava em primeiro plano quando congelou

    def __eq__(self, o):
        return isinstance(o, Target) and o.key == self.key


def monitor_source(m: Monitor, fps: int) -> str:
    if m.dxgi >= 0:
        return f"ddagrab=output_idx={m.dxgi}:framerate={fps}:draw_mouse=1"
    return f"gfxcapture=hmonitor={m.hmon}:max_framerate={fps}:capture_cursor=1"


def window_source(w: Window, m: Monitor, fps: int) -> str:
    return (f"gfxcapture=hwnd={w.hwnd}:max_framerate={fps}:capture_cursor=1:capture_border=0:display_border=0"
            f":width={m.w}:height={m.h}:resize_mode=scale_aspect:scale_mode=bicubic")


FREEZE_FPS = 30
STILL = "still.png"        # na pasta da gravação (o FFmpeg roda nela: caminho sem "C:", que o lavfi não aceita)


def freeze_source(has_still: bool, w: int, h: int) -> str:
    """Imagem parada no tamanho w x h: a última imagem gravada da janela, ou preto se não houver.
    Quadros comuns (não da placa): o VideoRing não faz hwdownload neles."""
    if not has_still:
        return f"color=c=black:size={w}x{h}:rate={FREEZE_FPS},format=nv12"
    return (f"movie={STILL},scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
            f"format=nv12,loop=loop=-1:size=1:start=0,setpts=N/{FREEZE_FPS}/TB,realtime")


def freeze(t: Target, has_still: bool, why: str) -> Target:
    """A versão "imagem parada" do alvo de janela t."""
    return Target("freeze", t.label, freeze_source(has_still, t.w, t.h), f"f:{t.hwnd}:{t.w}x{t.h}", t.hwnd,
                  t.minimized, t.w, t.h, why, foreground(t.hwnd) if why == "stall" else False)


def resolve(mode: str, window_exe: str, game_exe: str, monitor_dev: str, fps: int) -> Target | None:
    """O que gravar agora. mode: "screen" | "game" | "window".
    Jogo/janela sem janela aberta: grava o monitor escolhido, para o atalho nunca salvar um vazio.
    Janela minimizada: devolve a janela com minimized=True (quem chama decide: imagem parada)."""
    mons = monitors()
    mon = pick_monitor(monitor_dev, mons)
    if mon is None:
        return None
    exe = game_exe if mode == "game" else window_exe if mode == "window" else ""
    w = find_window(exe) if exe else None
    if w:
        wm = window_monitor(w.hwnd, mons) or mon
        from .gameinfo import nice_name
        return Target("window", nice_name(w.exe), window_source(w, wm, fps), f"w:{w.hwnd}:{wm.w}x{wm.h}:{fps}",
                      w.hwnd, w.minimized, wm.w, wm.h)
    return Target("monitor", f"Monitor {mon.num}", monitor_source(mon, fps), f"m:{mon.device}:{mon.dxgi}:{fps}")
