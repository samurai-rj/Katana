"""Aviso rápido por cima do jogo: "Salvando clipe…" no atalho e "✓ Clipe salvo · 30 s · GTA V" quando termina.

Mesma técnica do Overlay de FPS (janela em camadas, transparente ao clique, sem roubar o foco), com duas diferenças:
- fica FORA da captura (SetWindowDisplayAffinity): o aviso nunca aparece nos clipes e gravações;
- a janela só existe enquanto o aviso está na tela: uma thread cria, anima, some e destrói. Parado, custo zero.

Aparece em janela sem borda e na tela cheia "otimizada" do Windows 10/11; na tela cheia exclusiva antiga, não
(aí o bipe dos Clipes é a confirmação).
"""
from __future__ import annotations

import ctypes
import logging
import os
import threading
import time
from ctypes import byref, wintypes

import numpy as np
from PIL import Image, ImageDraw

from ..fps_overlay.overlay import (BITMAPINFOHEADER, BLENDFUNCTION, HWND_TOPMOST, MONITORINFO, SWP, WNDCLASSW, WNDPROC,
                                   WS_EX, WS_POPUP, _font, _g32, _u32)

log = logging.getLogger("katana.ingame")

CLASS = "KatanaIngame"
KINDS = ("ok", "busy", "error", "rec")
MAX_W = 460                     # largura máxima (escala 1): texto comprido vira "…"
WDA_EXCLUDEFROMCAPTURE = 0x11
FADE_IN, FADE_OUT, RISE = 0.14, 0.28, 10

BG = (16, 17, 21, 238)
EDGE = (255, 255, 255, 26)
TEXT = (240, 240, 244, 255)
DIM = (168, 170, 182, 255)
RED = (229, 50, 45, 255)
GREEN = (46, 204, 113, 255)

_proc = WNDPROC(lambda h, m, w, l: _u32.DefWindowProcW(h, m, w, l))
_registered = False
_lock = threading.Lock()
_state: dict = {}               # o aviso atual: title, sub, kind, until, ver
_thread: threading.Thread | None = None
last: dict = {}                 # o último pedido (para os testes e o log)


# ------------------------------------------------------------ desenho
def _fit(text: str, font, width: float) -> str:
    if font.getlength(text) <= width:
        return text
    while text and font.getlength(text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


def render(title: str, sub: str, kind: str, scale: float) -> Image.Image:
    """Pílula: ícone redondo à esquerda (✓ / ● / ✕ / pontinhos) e duas linhas de texto. Desenhada 3x maior e reduzida
    (bordas suaves)."""
    s = max(0.6, scale)
    k = 3                                                       # superamostragem
    S = s * k
    big, small = _font(True, round(15 * S)), _font(False, round(12.5 * S))
    pad, icon, gap = round(10 * S), round(32 * S), round(11 * S)
    maxtext = (MAX_W * s - 2 * pad / k - icon / k - gap / k - 14 * s) * k
    title = _fit(title, big, maxtext)
    sub = _fit(sub, small, maxtext) if sub else ""
    tw = max(big.getlength(title), small.getlength(sub) if sub else 0)
    W = int(pad + icon + gap + tw + round(16 * S))
    H = int(icon + 2 * pad)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, W - 1, H - 1), radius=H // 2, fill=BG, outline=EDGE, width=max(1, round(S)))
    # ícone
    x0, y0 = pad, pad
    c = {"ok": RED, "busy": (60, 62, 72, 255), "error": (120, 30, 28, 255), "rec": RED}[kind]
    d.ellipse((x0, y0, x0 + icon, y0 + icon), fill=c)
    cx, cy, r = x0 + icon / 2, y0 + icon / 2, icon / 2
    lw = max(2, round(2.6 * S))
    if kind == "ok":                                            # ✓ com um risco de corte
        d.line([(cx - r * .42, cy + r * .02), (cx - r * .1, cy + r * .34), (cx + r * .46, cy - r * .36)],
               fill=TEXT, width=lw, joint="curve")
    elif kind == "error":                                       # ✕
        e = r * .36
        d.line([(cx - e, cy - e), (cx + e, cy + e)], fill=TEXT, width=lw)
        d.line([(cx - e, cy + e), (cx + e, cy - e)], fill=TEXT, width=lw)
    elif kind == "rec":                                         # ● gravando
        e = r * .38
        d.ellipse((cx - e, cy - e, cx + e, cy + e), fill=TEXT)
    else:                                                       # … salvando
        e = r * .11
        for i in (-1, 0, 1):
            d.ellipse((cx + i * r * .38 - e, cy - e, cx + i * r * .38 + e, cy + e), fill=TEXT)
    # texto
    tx = x0 + icon + gap
    th = big.getbbox("Ag")[3]
    sh = small.getbbox("Ag")[3] if sub else 0
    ty = (H - th - (sh + round(2 * S) if sub else 0)) / 2 - round(1 * S)
    d.text((tx, ty), title, font=big, fill=TEXT)
    if sub:
        d.text((tx, ty + th + round(2 * S)), sub, font=small, fill=DIM)
    return im.resize((max(1, round(W / k)), max(1, round(H / k))), Image.LANCZOS)


# ------------------------------------------------------------ mostrar
def _own_front() -> bool:
    """A janela do próprio Katana está na frente? Então o aviso da janela (com o corte) já aparece."""
    pid = wintypes.DWORD()
    _u32.GetWindowThreadProcessId(_u32.GetForegroundWindow(), byref(pid))
    return pid.value == os.getpid()


def show(title: str, sub: str = "", kind: str = "ok", secs: float = 2.6, *, own_front: bool | None = None,
         force: bool = False) -> None:
    """Mostra (ou troca) o aviso por `secs` segundos. Seguro de chamar de qualquer thread."""
    global _thread
    if kind not in KINDS:
        kind = "ok"
    front = _own_front() if own_front is None else own_front
    shown = force or not front
    last.clear()
    last.update(title=title, sub=sub, kind=kind, shown=shown, at=time.time())
    if not shown:
        return
    with _lock:
        _state.update(title=title, sub=sub, kind=kind, until=time.monotonic() + secs,
                      ver=_state.get("ver", 0) + 1)
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_run, name="ingame", daemon=True)
            _thread.start()


def busy() -> bool:
    return _thread is not None and _thread.is_alive()


def _create():
    global _registered
    hinst = ctypes.windll.kernel32.GetModuleHandleW(None)
    if not _registered:
        wc = WNDCLASSW()
        wc.lpfnWndProc = _proc
        wc.hInstance = hinst
        wc.lpszClassName = CLASS
        _u32.RegisterClassW(byref(wc))
        _registered = True
    h = _u32.CreateWindowExW(WS_EX, CLASS, "Katana aviso", WS_POPUP, 0, 0, 1, 1, None, None, hinst, None)
    if not h:
        raise OSError(ctypes.GetLastError(), "não deu para criar a janela do aviso")
    _u32.SetWindowDisplayAffinity(h, WDA_EXCLUDEFROMCAPTURE)    # nunca entra nos clipes
    return h


def _where(im_w: int) -> tuple[int, int, float]:
    """Topo, no centro do monitor do programa da frente; escala pelo DPI dele."""
    ref = _u32.GetForegroundWindow()
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(mi)
    _u32.GetMonitorInfoW(_u32.MonitorFromWindow(ref, 1), byref(mi))
    m = mi.rcMonitor
    return m.left + (m.right - m.left - im_w) // 2, m.top, (m.right - m.left)


def _blit(h, im: Image.Image, x: int, y: int, alpha: int) -> None:
    a = np.asarray(im, dtype=np.uint16)
    al = a[..., 3:4]
    bgra = np.concatenate([(a[..., 2::-1] * al // 255), al], axis=2).astype(np.uint8)
    w, hh = im.size
    screen = _u32.GetDC(None)
    mem = _g32.CreateCompatibleDC(screen)
    bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -hh, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    bmp = _g32.CreateDIBSection(mem, byref(bmi), 0, byref(bits), None, 0)
    try:
        ctypes.memmove(bits, bgra.tobytes(), w * hh * 4)
        old = _g32.SelectObject(mem, bmp)
        pt, size, src = wintypes.POINT(x, y), wintypes.SIZE(w, hh), wintypes.POINT(0, 0)
        blend = BLENDFUNCTION(0, 0, max(0, min(255, alpha)), 1)
        _u32.UpdateLayeredWindow(h, screen, byref(pt), byref(size), mem, byref(src), 0, byref(blend), 2)
        _g32.SelectObject(mem, old)
    finally:
        _g32.DeleteObject(bmp)
        _g32.DeleteDC(mem)
        _u32.ReleaseDC(None, screen)


def _pump() -> None:
    msg = wintypes.MSG()
    while _u32.PeekMessageW(byref(msg), None, 0, 0, 1):
        _u32.TranslateMessage(byref(msg))
        _u32.DispatchMessageW(byref(msg))


def _run() -> None:
    global _thread
    h = None
    try:
        h = _create()
        ver, im, pos = -1, None, (0, 0)
        level = 0.0                                             # 0 = invisível, 1 = inteiro
        t_last = time.monotonic()
        shown = False
        while True:
            _pump()
            now = time.monotonic()
            dt, t_last = now - t_last, now
            with _lock:
                st = dict(_state)
            if st["ver"] != ver:                                # texto novo: redesenha (e volta a aparecer)
                ver = st["ver"]
                dpi = _u32.GetDpiForWindow(_u32.GetForegroundWindow()) or 96
                im = render(st["title"], st["sub"], st["kind"], dpi / 96)
                x, top, _ = _where(im.width)
                pos = (x, top + round(26 * dpi / 96))
            fading_out = now >= st["until"]
            if fading_out:
                level = max(0.0, level - dt / FADE_OUT)
                if level <= 0:
                    with _lock:                                 # nenhum aviso novo chegou no meio: acabou
                        if _state["ver"] == ver:
                            break
                    continue
            else:
                level = min(1.0, level + dt / FADE_IN)
            ease = 1 - (1 - level) ** 3
            _blit(h, im, pos[0], pos[1] - round(RISE * (1 - ease)), round(255 * ease))
            if not shown:
                _u32.ShowWindow(h, 4)                           # SW_SHOWNOACTIVATE
                _u32.SetWindowPos(h, HWND_TOPMOST, 0, 0, 0, 0, SWP)
                shown = True
            moving = (0 < level < 1) or fading_out
            time.sleep(0.016 if moving else 0.05)
    except Exception:  # noqa: BLE001
        log.debug("aviso no jogo", exc_info=True)
    finally:
        if h:
            _u32.DestroyWindow(h)
        with _lock:
            _thread = None
