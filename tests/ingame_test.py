"""Aviso no jogo ("✓ Clipe salvo"): desenho, janela que não rouba o foco, fora da captura, some sozinha.
Abre um aviso de verdade no topo da tela por ~2 s. Rode com:  .venv\\Scripts\\python.exe tests\\ingame_test.py
"""
from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from katana.modules.clips import ingame  # noqa: E402

u32 = ctypes.windll.user32
u32.FindWindowW.restype = wintypes.HWND
u32.GetWindowLongW.restype = ctypes.c_long
ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


def wait(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(0.03)
    return cond()


def hwnd():
    return u32.FindWindowW(ingame.CLASS, None)


# ---- desenho
sizes = {}
for kind in ingame.KINDS:
    im = ingame.render("Clipe salvo", "30 s · GTA V", kind, 1.0)
    sizes[kind] = im.size
    alpha = im.getchannel("A")
    check(f"desenho '{kind}': RGBA, cantos transparentes e miolo opaco",
          im.mode == "RGBA" and alpha.getpixel((0, 0)) == 0 and alpha.getpixel((im.width // 2, im.height // 2)) > 200, im.size)
big = ingame.render("Clipe salvo", "30 s · GTA V", "ok", 1.5)
check("escala maior = aviso maior", big.width > sizes["ok"][0] and big.height > sizes["ok"][1], (sizes["ok"], big.size))
long = ingame.render("Não salvou", "x" * 400, "error", 1.0)
check("texto enorme não estica o aviso sem limite", long.width <= ingame.MAX_W * 1.0 + 2, long.size)

# ---- janela
check("sem aviso: nenhuma janela parada esperando", not hwnd())
fg = u32.GetForegroundWindow()
ingame.show("Clipe salvo", "30 s · teste", "ok", secs=1.2, force=True)
h = wait(hwnd)
check("aviso aparece", h and u32.IsWindowVisible(h), h)
if h:
    aff = wintypes.DWORD()
    u32.GetWindowDisplayAffinity(h, ctypes.byref(aff))
    check("fora da captura (não aparece nos clipes)", aff.value == 0x11, hex(aff.value))
    ex = u32.GetWindowLongW(h, -20) & 0xFFFFFFFF                # GWL_EXSTYLE
    check("por cima, clique atravessa, não rouba foco",
          all(ex & f for f in (0x8, 0x20, 0x80000, 0x8000000)), hex(ex))
    check("não roubou o foco", u32.GetForegroundWindow() == fg)
    r = wintypes.RECT()
    u32.GetWindowRect(h, ctypes.byref(r))
    from katana.modules.fps_overlay.overlay import MONITORINFO
    u32.MonitorFromWindow.restype = wintypes.HMONITOR
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(mi)
    u32.GetMonitorInfoW(u32.MonitorFromWindow(fg, 1), ctypes.byref(mi))   # o monitor do programa da frente
    m = mi.rcMonitor
    check("no topo e no centro do monitor do programa da frente",
          m.top <= r.top < m.top + 120 and abs((r.left + r.right) / 2 - (m.left + m.right) / 2) <= 2,
          ((r.left, r.top, r.right), (m.left, m.top, m.right)))
time.sleep(0.4)
ingame.show("Não salvou", "a gravação ainda está começando", "error", secs=1.0, force=True)
check("aviso novo troca o texto na mesma janela", ingame.last["title"] == "Não salvou" and hwnd() == h, ingame.last)
gone = wait(lambda: not hwnd(), 4)
check("some sozinho e a janela é destruída (custo zero parado)", gone)
check("thread do aviso terminou", wait(lambda: not ingame.busy(), 2))

# ---- não aparece por cima da própria janela do Katana
ingame.show("Clipe salvo", "", "ok", secs=1.0, own_front=True)
check("com a janela do Katana na frente: não mostra (o aviso da janela já aparece)",
      not wait(hwnd, 0.5) and ingame.last["title"] == "Clipe salvo" and ingame.last["shown"] is False, ingame.last)

print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
