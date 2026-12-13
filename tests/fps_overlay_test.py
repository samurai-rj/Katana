"""Teste do Overlay de FPS sem fotografar a tela: contas com horários sintéticos, desenho do painel numa imagem,
e a janela conferida pelo próprio Windows (visível, clique passa, fora das gravações, não rouba o foco).
O painel aparece ~2 s no canto de baixo à direita do monitor principal.
Rode com:  .venv\\Scripts\\python.exe tests\\fps_overlay_test.py [pasta_para_o_png]
"""
from __future__ import annotations

import ctypes
import sys
import tempfile
import time
from ctypes import byref, wintypes
from pathlib import Path

import os  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["KATANA_DATA"] = tempfile.mkdtemp(prefix="katana-fps-data-")     # config de teste, não a sua
from katana.core import fps  # noqa: E402
from katana.modules.fps_overlay import overlay as ov  # noqa: E402

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="katana-fps-"))
OUT.mkdir(parents=True, exist_ok=True)
u32 = ctypes.windll.user32
ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


# ---- contas: 100 FPS certinho por 5 s, com 3 engasgos de 50 ms
fr = fps.Frames()
t = 1_000_000_000
for i in range(500):
    t += 500_000 if i in (100, 250, 400) else 100_000          # 100 ns: 10 ms = 100_000
    fr.add(42, t)
st = fr.stats(42, now=t + 1000)
check("FPS de 100 quadros/s", st and abs(st["fps"] - 100) < 1.5, st)
check("1% mais lentos pega os engasgos (~20 FPS)", st and st["low1"] and 15 < st["low1"] < 30, st and st["low1"])
check("tempo de quadro ~10 ms", st and abs(st["ms"] - 10) < 0.2, st and st["ms"])
check("programa parado há 3 s some", fr.stats(42, now=t + 30_000_000) is None)
check("ativos lista o programa", 42 in fr.active(now=t + 1000))

# ---- desenho
im = ov.render([("1% low", "99 FPS"), ("CPU", "52%"), ("GPU", "67% · 67°C")], "224", 1.0)
im.save(OUT / "overlay-painel.png")
check("painel desenhado com transparência", im.mode == "RGBA" and im.getpixel((0, 0))[3] == 0
      and im.getpixel((im.width // 2, im.height // 2))[3] > 0, f"{im.size} → {OUT / 'overlay-painel.png'}")
big = ov.render([("CPU", "1%")], "60", 1.3)
check("tamanho grande é maior", big.width > ov.render([("CPU", "1%")], "60", 0.85).width)

# ---- janela de verdade
fg_before = u32.GetForegroundWindow()
state = {"show": True}
panel = {"rows": [("CPU", "10%")], "fps": "123", "corner": "br", "scale": 1.0, "hide_in_capture": True,
         "hwnd_ref": None}
o = ov.Overlay(lambda: panel if state["show"] else None, period=0.2)
time.sleep(1.2)
h = o.hwnd
check("janela criada", h)
ex = u32.GetWindowLongW(h, -20) & 0xFFFFFFFF if h else 0
need = 0x00080000 | 0x00000020 | 0x00000008 | 0x08000000
check("transparente ao clique, por cima, sem pegar foco", ex & need == need, hex(ex))
check("visível", h and u32.IsWindowVisible(h))
aff = wintypes.DWORD()
u32.GetWindowDisplayAffinity(h, byref(aff))
check("fica fora das gravações/clipes", aff.value == 0x11, hex(aff.value))
r = wintypes.RECT()
u32.GetWindowRect(h, byref(r))
mi = ov.MONITORINFO()
mi.cbSize = ctypes.sizeof(mi)
u32.GetMonitorInfoW(u32.MonitorFromWindow(u32.GetForegroundWindow() or h, 1), byref(mi))
m = mi.rcMonitor
check("no canto de baixo à direita", m.right - 60 < r.right <= m.right and m.bottom - 60 < r.bottom <= m.bottom,
      (r.left, r.top, r.right, r.bottom))
check("não roubou o foco", u32.GetForegroundWindow() == fg_before)
panel["hide_in_capture"] = False
time.sleep(0.6)
u32.GetWindowDisplayAffinity(h, byref(aff))
check("opção 'aparecer nos clipes' libera a captura", aff.value == 0, hex(aff.value))
state["show"] = False
time.sleep(0.6)
check("esconde quando não há o que mostrar", not u32.IsWindowVisible(h))
o.close()
check("fecha a janela", not u32.IsWindow(h))

# ---- sessão de eventos
mon = fps.Monitor()
try:
    mon.start()
    time.sleep(1.5)
    q = fps._props()
    alive = ctypes.windll.advapi32.ControlTraceW(0, fps.SESSION, byref(q), 0) == 0     # QUERY
    check("sessão de eventos aberta", alive)
    check("recebe quadros de algum programa", len(mon.frames.by_pid) > 0, len(mon.frames.by_pid))
finally:
    mon.stop()
q = fps._props()
check("sessão fechada ao parar", ctypes.windll.advapi32.ControlTraceW(0, fps.SESSION, byref(q), 0) != 0)
s = fps.System()
time.sleep(0.6)
v = s.read()
check("CPU e GPU", v["cpu"] is not None and v["gpu"] is not None, v)

# ---- o módulo ligado de verdade (config temporária); o atalho é chamado direto, sem apertar teclas no seu jogo
from katana.core import hotkeys as hk  # noqa: E402
from katana.core.config import Config  # noqa: E402
from katana.modules.fps_overlay import FpsOverlay  # noqa: E402

cfg = Config()
mod = FpsOverlay(cfg, lambda: None)
mod.cfg.update({"when": "always", "corner": "br"})
mod.start()
try:
    time.sleep(1.5)
    w = mod.overlay.hwnd
    check("módulo ligado: overlay aparece (modo 'sempre')", w and u32.IsWindowVisible(w), mod.status())
    check("sem aviso de permissão (sua conta pode ler os eventos)", not mod.fps_error, mod.fps_error)
    mods, vk = hk.parse(mod.combo)
    taken = not u32.RegisterHotKey(None, 0x7ABC, mods, vk)
    if not taken:
        u32.UnregisterHotKey(None, 0x7ABC)
    check("atalho reservado para o overlay", mod._hid is not None and taken, hk.label(mod.combo))
    mod.toggle()
    time.sleep(0.8)
    check("atalho esconde", not u32.IsWindowVisible(w) and "Escondido" in mod.status()[0], mod.status())
    mod.toggle()
    time.sleep(0.8)
    check("atalho mostra de novo", u32.IsWindowVisible(w))
    r1 = wintypes.RECT()
    u32.GetWindowRect(w, byref(r1))
    mod.set_setting("corner", "tl")
    mod.set_setting("size", "1.3")
    time.sleep(0.8)
    r2 = wintypes.RECT()
    u32.GetWindowRect(w, byref(r2))
    check("muda de canto e de tamanho na hora", r2.left < r1.left and r2.top < r1.top
          and (r2.right - r2.left) > (r1.right - r1.left), ((r1.left, r1.top), (r2.left, r2.top)))
    bad = False
    try:
        mod.set_setting("corner", "meio")
    except ValueError:
        bad = True
    check("recusa opção inválida", bad)
    mod.set_setting("when", "game")
    check("opções aparecem no cartão", [f["key"] for f in mod.settings()][:4] == ["hotkey", "when", "corner", "size"])
finally:
    mod.stop()
time.sleep(0.3)
check("desligar fecha a janela", not u32.IsWindow(w))
q = fps._props()
check("desligar fecha a sessão de eventos", ctypes.windll.advapi32.ControlTraceW(0, fps.SESSION, byref(q), 0) != 0)
free = u32.RegisterHotKey(None, 0x7ABD, mods, vk)
if free:
    u32.UnregisterHotKey(None, 0x7ABD)
check("desligar solta o atalho", free)

print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
