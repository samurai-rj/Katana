"""Mede a memória da janela (WebView2) aberta, escondida na bandeja e reaberta.
Confere também que a janela volta funcionando. Rode com:  .venv\\Scripts\\python.exe tests\\memory_idle.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="katana-mem-"))
os.environ.update(KATANA_DATA=str(TMP / "data"), KATANA_STARTUP_DIR=str(TMP / "startup"),
                  KATANA_INSTANCE="-mem", KATANA_NULL_OUT="1", KATANA_REPLAY_FAKE="1",
                  KATANA_REPLAYS=str(TMP / "replays"), KATANA_CLIPS=str(TMP / "clips"),
                  KATANA_CLIPBUF=str(TMP / "clipbuf"))
sys.path.insert(0, str(ROOT))
import psutil  # noqa: E402

from katana import app as kapp  # noqa: E402
from katana.core import logs, single  # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


def web_mb():
    tot = 0
    for k in psutil.Process().children(recursive=True):
        if k.name().lower().startswith("msedgewebview2"):
            try:
                tot += k.memory_full_info().uss
            except Exception:
                pass
    return tot / 1e6


def driver(app):
    try:
        for _ in range(150):
            if app.loaded:
                break
            time.sleep(0.1)
        time.sleep(8)
        a = web_mb()
        print(f"  info  janela aberta (8 s): {a:.0f} MB")
        app.hide()
        time.sleep(8)
        info = {}

        def peek():
            info["nivel"] = str(app.window.native.browser.webview.CoreWebView2.MemoryUsageTargetLevel)
        from katana.core.webmem import _run_on_ui
        _run_on_ui(app.window, peek)
        b = web_mb()
        print(f"  info  escondida (8 s depois): {b:.0f} MB")
        check("escondida: Edge em modo de pouca memória", info.get("nivel") == "Low", info)
        check("escondida usa menos memória", b < a, f"{a:.0f} → {b:.0f} MB")
        app.show()
        time.sleep(1.5)
        n = app.window.evaluate_js("document.querySelectorAll('.mod').length")
        check("reabre funcionando (página responde)", n and n >= 2, n)
        app.registry.set_enabled("replay", True)
        time.sleep(1.5)
        st = app.window.evaluate_js("[...document.querySelectorAll('.mod.running')].length")
        check("estado atualiza depois de reabrir", st and st >= 1, st)
        app.registry.set_enabled("replay", False)
        time.sleep(5)
        c = web_mb()
        print(f"  info  reaberta: {c:.0f} MB")
        app.hide()
        time.sleep(8)
        d = web_mb()
        print(f"  info  escondida de novo: {d:.0f} MB")
        check("depois de usar, esconder devolve memória", d < c * 0.8, f"{c:.0f} → {d:.0f} MB")
    except Exception as e:  # noqa: BLE001
        check("sem exceção", False, repr(e))
    finally:
        app.quit()


logs.setup()
assert single.acquire()
a = kapp.App(tray_only=False)
orig = a._after_start


def after():
    orig()
    threading.Thread(target=driver, args=(a,), daemon=True).start()


a._after_start = after
a.run()
print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
