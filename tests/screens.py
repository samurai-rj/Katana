"""Tira prints das páginas da janela (para revisar o visual e para o README).

Rode com:  .venv\\Scripts\\python.exe tests\\screens.py [pasta_saida]
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs"
TMP = Path(tempfile.mkdtemp(prefix="katana-shots-"))
os.environ["KATANA_DATA"] = str(TMP / "data")
os.environ["KATANA_STARTUP_DIR"] = str(TMP / "startup")
os.environ.setdefault("KATANA_DEV", "0")
os.environ["KATANA_INSTANCE"] = "-shots"
sys.path.insert(0, str(ROOT))

import win32con  # noqa: E402
import win32gui  # noqa: E402
import win32process  # noqa: E402
from PIL import ImageGrab  # noqa: E402

from katana import app as kapp  # noqa: E402
from katana.core import logs, single  # noqa: E402


def grab(app, name):
    h = None

    def cb(x, _):
        nonlocal h
        if (win32gui.GetWindowText(x) == "Katana" and win32gui.GetClassName(x).startswith("WindowsForms")
                and win32process.GetWindowThreadProcessId(x)[1] == os.getpid()):   # só a janela deste teste
            h = x
    win32gui.EnumWindows(cb, None)
    win32gui.ShowWindow(h, win32con.SW_RESTORE)
    try:
        win32gui.SetForegroundWindow(h)
    except Exception:
        pass
    time.sleep(0.6)
    # área cliente (sem a barra de título)
    l, t, r, b = win32gui.GetClientRect(h)
    x, y = win32gui.ClientToScreen(h, (0, 0))
    img = ImageGrab.grab((x, y, x + r, y + b), all_screens=True)
    OUT.mkdir(parents=True, exist_ok=True)
    img.save(OUT / f"{name}.png", optimize=True)
    print("salvo", OUT / f"{name}.png", img.size)


def driver(app):
    try:
        for _ in range(150):
            if app.loaded:
                break
            time.sleep(0.1)
        time.sleep(0.8)
        js = app.window.evaluate_js
        if "demo" in app.registry.modules:
            app.registry.set_enabled("demo", True)
            time.sleep(1.5)
        if os.environ.get("KATANA_NULL_OUT") == "1":
            cm = app.registry.modules["clean_mic"]
            if os.environ.get("KATANA_FAKE_METERS") == "1":   # mic no mudo: medidores de exemplo só para o print
                cm.live = lambda: {"in": -14.0, "out": -9.0, "gr": 4.2, "gate": True, "vad": 0.97,
                                   "bypass": False, "silent": False}
                cm.status = lambda: ("Ligado · Natural", "ok")
            app.registry.set_enabled("clean_mic", True)
            time.sleep(1.5)
        if os.environ.get("KATANA_REPLAY_FAKE") == "1":   # bipes sintéticos, nunca o som de verdade
            app.registry.set_enabled("replay", True)
            time.sleep(3)
        if os.environ.get("KATANA_AUDIODEV_FAKE") == "1":   # dispositivos de mentira
            app.registry.set_enabled("audio_profiles", True)
            ap = app.registry.modules["audio_profiles"]
            ap.create("Fone para call")
            ap.dev.call({"cmd": "apply", "out": "o2", "in": "i2", "comm": True, "vol_out": 80, "vol_in": 100})
            ap.create("Caixa para filme")
            ap.cfg["hotkeys"] = True
            ap.apply(ap.profiles[0]["id"], quiet=True)
            app.registry._emit()
            time.sleep(1.5)
        if os.environ.get("KATANA_CLIPS_FAKE") == "1":       # imagem de teste, não a tela
            app.registry.set_enabled("clips", True)
            time.sleep(4)
            js("[...document.querySelectorAll('.mod')].find(e => e.querySelector('h3').textContent === 'Clipes')"
               ".scrollIntoView()")
            time.sleep(0.8)
            grab(app, "katana-clipes")
            js("window.scrollTo(0, 0); document.querySelector('.content, main')?.scrollTo(0, 0)")
            time.sleep(0.5)
        if os.environ.get("KATANA_LIB_SHOTS") == "1":         # só com KATANA_CLIPS apontando para clipes de teste
            js("document.querySelector('[data-page=library]').click()")
            time.sleep(2.5)
            grab(app, "katana-biblioteca")
            js("document.querySelector('.clip .thumb').click()")
            time.sleep(2.5)
            st = js("(() => { const v = document.querySelector('#player-video');"
                    " return {t: v.currentTime, ready: v.readyState, err: v.error && v.error.code, w: v.videoWidth}; })()")
            print("player:", st)
            grab(app, "katana-player")
            js("document.querySelector('#player-close').click()")
            time.sleep(0.3)
            # editor: abre o 1º clipe que tem 'Jogo', desliga 'Outros sons', escolhe um trecho e toca
            js("[...document.querySelectorAll('.clip')].find(e => e.textContent.includes('Outros sons'))"
               ".querySelector('[data-act=edit]').click()")
            time.sleep(2)
            js("[...document.querySelectorAll('.ed-track')].find(e => e.textContent.includes('Outros sons'))"
               ".querySelector('input').click()")
            js("ED.a = ED.info.dur * 0.2; ED.b = ED.info.dur * 0.8; edSeek(ED.a); edToggle()")
            time.sleep(1.5)
            st = js("(() => { const v = edV(), a = edA(); return {video: +v.currentTime.toFixed(2), audio: +a.currentTime.toFixed(2),"
                    " tocando: !v.paused && !a.paused, mudo: v.muted, prev: a.getAttribute('src'), err: v.error && v.error.code}; })()")
            print("editor:", st)
            grab(app, "katana-editor")
            n0 = js("document.querySelectorAll('.clip').length")
            js("document.querySelector('#ed-export').click()")
            t0 = time.time()
            while time.time() - t0 < 30 and not js("document.querySelector('#editor').hidden"):
                time.sleep(0.3)
            time.sleep(1.5)
            print("exportou pela tela:", js("document.querySelector('#editor').hidden"), f"em {time.time() - t0:.1f} s,",
                  "clipes", n0, "->", js("document.querySelectorAll('.clip').length"), "| aviso:", js("document.querySelector('#toast').textContent"))
            js("document.querySelector('[data-page=modules]').click()")
        grab(app, "katana-modulos")
        js("document.querySelector('.content, main')?.scrollBy(0, 2000); window.scrollBy(0, 2000)")
        grab(app, "katana-modulos-2")
        js("document.querySelector('[data-page=settings]').click()")
        grab(app, "katana-config")
        js("document.querySelector('[data-page=about]').click()")
        grab(app, "katana-sobre")
    finally:
        app.quit()


logs.setup()
assert single.acquire(), "feche o Katana antes"
a = kapp.App(tray_only=False)
_orig = a._after_start


def _after():
    _orig()
    threading.Thread(target=driver, args=(a,), daemon=True).start()


a._after_start = _after
a.run()
