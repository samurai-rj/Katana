"""A janelinha por cima do jogo: transparente, o clique passa por ela, não rouba o foco.

Desenhada com Pillow numa imagem com transparência e entregue ao Windows por UpdateLayeredWindow, ~2 vezes
por segundo. Roda numa thread própria com o laço de mensagens dela.

Aparece por cima de jogos em janela sem borda e na tela cheia "otimizada" do Windows 10/11 (o padrão hoje).
Jogos em tela cheia EXCLUSIVA antiga tomam a tela inteira e nenhuma janela aparece por cima.
"""
from __future__ import annotations

import ctypes
import logging
import threading
from ctypes import byref, wintypes
from typing import Callable

import numpy as np
from PIL import Image, ImageDraw, ImageFont

log = logging.getLogger("katana.overlay")

_u32 = ctypes.windll.user32
_g32 = ctypes.windll.gdi32

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
_u32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_u32.DefWindowProcW.restype = LRESULT
_u32.CreateWindowExW.restype = wintypes.HWND
_u32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                 wintypes.HINSTANCE, wintypes.LPVOID]
_u32.GetDC.restype = wintypes.HDC
_u32.GetDC.argtypes = [wintypes.HWND]
_u32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
_g32.CreateCompatibleDC.restype = wintypes.HDC
_g32.CreateCompatibleDC.argtypes = [wintypes.HDC]
_g32.CreateDIBSection.restype = wintypes.HBITMAP
_g32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
                                  wintypes.HANDLE, wintypes.DWORD]
_g32.SelectObject.restype = wintypes.HGDIOBJ
_g32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
_g32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
_g32.DeleteDC.argtypes = [wintypes.HDC]
_u32.MonitorFromWindow.restype = wintypes.HMONITOR
_u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
_u32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
_u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                              wintypes.UINT]
_u32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
_u32.UpdateLayeredWindow.argtypes = [wintypes.HWND, wintypes.HDC, ctypes.c_void_p, ctypes.c_void_p, wintypes.HDC,
                                     ctypes.c_void_p, wintypes.COLORREF, ctypes.c_void_p, wintypes.DWORD]

WS_POPUP = 0x80000000
WS_EX = 0x00080000 | 0x00000020 | 0x00000008 | 0x00000080 | 0x08000000   # LAYERED TRANSPARENT TOPMOST TOOLWINDOW NOACTIVATE
HWND_TOPMOST = wintypes.HWND(-1)
SWP = 0x0001 | 0x0002 | 0x0010                                              # NOSIZE NOMOVE NOACTIVATE
WDA_NONE, WDA_EXCLUDEFROMCAPTURE = 0x0, 0x11

CORNERS = {"tl": "Canto de cima, esquerda", "tr": "Canto de cima, direita",
           "bl": "Canto de baixo, esquerda", "br": "Canto de baixo, direita"}


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH), ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte), ("SourceConstantAlpha", ctypes.c_ubyte),
                ("AlphaFormat", ctypes.c_ubyte)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


_CLASS = "KatanaOverlay"
_proc = WNDPROC(lambda h, m, w, l: _u32.DefWindowProcW(h, m, w, l))
_registered = False


def _font(bold: bool, size: int) -> ImageFont.FreeTypeFont:
    for name in (("segoeuib.ttf", "seguisb.ttf") if bold else ("segoeui.ttf",)):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


# Cores (mesma linha da janela do Katana: fundo escuro, vermelho de destaque)
BG = (14, 14, 18, 178)
TEXT = (236, 236, 240, 255)
DIM = (160, 160, 172, 255)
ACCENT = (229, 72, 77, 255)


def render(rows: list[tuple[str, str]], fps: str, scale: float) -> Image.Image:
    """Painel: FPS grande em cima e linhas pequenas "rótulo valor" embaixo."""
    s = max(0.6, scale)
    big, small = _font(True, round(26 * s)), _font(False, round(13 * s))
    pad, gap = round(10 * s), round(3 * s)
    lab_w = max((small.getlength(k) for k, _ in rows), default=0)
    w = max(big.getlength(fps) + small.getlength(" FPS"),
            max((lab_w + round(8 * s) + small.getlength(v) for _, v in rows), default=0))
    bh = big.getbbox("0")[3]
    sh = small.getbbox("Ag")[3]
    h = bh + (len(rows) * (sh + gap) + gap if rows else 0)
    W, H = int(w + 2 * pad), int(h + 2 * pad)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, W - 1, H - 1), radius=round(8 * s), fill=BG)
    x, y = pad, pad
    d.text((x, y), fps, font=big, fill=TEXT)
    d.text((x + big.getlength(fps) + round(3 * s), y + bh - sh), "FPS", font=small, fill=ACCENT)
    y += bh + gap * 2
    for k, v in rows:
        d.text((x, y), k, font=small, fill=DIM)
        d.text((x + lab_w + round(8 * s), y), v, font=small, fill=TEXT)
        y += sh + gap
    return im


class Overlay:
    """get() devolve o que mostrar: None (esconder) ou dict com rows, fps, corner, scale, hide_in_capture, hwnd_ref
    (a janela do jogo, para achar o monitor)."""

    def __init__(self, get: Callable[[], dict | None], period: float = 0.5) -> None:
        self.get = get
        self.period = period
        self.stop_ev = threading.Event()
        self.hwnd = None
        self.shown = False
        self.thread = threading.Thread(target=self._run, name="overlay", daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.stop_ev.set()
        self.thread.join(3)

    # ------------------------------------------------------------ thread da janela
    def _create(self) -> None:
        global _registered
        hinst = ctypes.windll.kernel32.GetModuleHandleW(None)
        if not _registered:
            wc = WNDCLASSW()
            wc.lpfnWndProc = _proc
            wc.hInstance = hinst
            wc.lpszClassName = _CLASS
            _u32.RegisterClassW(byref(wc))
            _registered = True
        self.hwnd = _u32.CreateWindowExW(WS_EX, _CLASS, "Katana overlay", WS_POPUP, 0, 0, 1, 1, None, None, hinst,
                                         None)
        if not self.hwnd:
            raise OSError(ctypes.GetLastError(), "não deu para criar a janela do overlay")
        self.affinity = None

    def _pump(self) -> None:
        msg = wintypes.MSG()
        while _u32.PeekMessageW(byref(msg), None, 0, 0, 1):          # PM_REMOVE
            _u32.TranslateMessage(byref(msg))
            _u32.DispatchMessageW(byref(msg))

    def _run(self) -> None:
        try:
            self._create()
        except Exception:  # noqa: BLE001
            log.exception("overlay")
            return
        try:
            while not self.stop_ev.is_set():
                self._pump()
                try:
                    self._tick()
                except Exception:  # noqa: BLE001
                    log.debug("overlay tick", exc_info=True)
                self.stop_ev.wait(self.period)
        finally:
            _u32.DestroyWindow(self.hwnd)
            self.hwnd = None

    def _tick(self) -> None:
        info = self.get()
        if not info:
            if self.shown:
                _u32.ShowWindow(self.hwnd, 0)                         # SW_HIDE
                self.shown = False
            return
        want = WDA_EXCLUDEFROMCAPTURE if info.get("hide_in_capture") else WDA_NONE
        if want != self.affinity:
            _u32.SetWindowDisplayAffinity(self.hwnd, want)
            self.affinity = want
        ref = info.get("hwnd_ref") or _u32.GetForegroundWindow()
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(mi)
        _u32.GetMonitorInfoW(_u32.MonitorFromWindow(ref, 1), byref(mi))   # MONITOR_DEFAULTTOPRIMARY
        m = mi.rcMonitor
        dpi = _u32.GetDpiForWindow(ref) if ref else 96
        scale = info.get("scale", 1.0) * (dpi or 96) / 96
        im = render(info["rows"], info["fps"], scale)
        margin = round(12 * scale)
        corner = info.get("corner", "tl")
        x = m.left + margin if corner[1] == "l" else m.right - margin - im.width
        y = m.top + margin if corner[0] == "t" else m.bottom - margin - im.height
        self._blit(im, x, y)
        if not self.shown:
            _u32.ShowWindow(self.hwnd, 4)                             # SW_SHOWNOACTIVATE
            self.shown = True
        _u32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP)  # jogo pode ter vindo para frente

    def _blit(self, im: Image.Image, x: int, y: int) -> None:
        a = np.asarray(im, dtype=np.uint16)
        alpha = a[..., 3:4]
        bgra = np.concatenate([(a[..., 2::-1] * alpha // 255), alpha], axis=2).astype(np.uint8)  # pré-multiplicado
        w, h = im.size
        screen = _u32.GetDC(None)
        mem = _g32.CreateCompatibleDC(screen)
        bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        bmp = _g32.CreateDIBSection(mem, byref(bmi), 0, byref(bits), None, 0)
        try:
            ctypes.memmove(bits, bgra.tobytes(), w * h * 4)
            old = _g32.SelectObject(mem, bmp)
            pt, size, src = wintypes.POINT(x, y), wintypes.SIZE(w, h), wintypes.POINT(0, 0)
            blend = BLENDFUNCTION(0, 0, 255, 1)                       # AC_SRC_OVER, AC_SRC_ALPHA
            _u32.UpdateLayeredWindow(self.hwnd, screen, byref(pt), byref(size), mem, byref(src), 0, byref(blend), 2)
            _g32.SelectObject(mem, old)
        finally:
            _g32.DeleteObject(bmp)
            _g32.DeleteDC(mem)
            _u32.ReleaseDC(None, screen)
