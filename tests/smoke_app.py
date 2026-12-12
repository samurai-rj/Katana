"""Teste de fumaça do esqueleto: abre o app de verdade, mexe em tudo e sai.

Usa uma pasta de dados e uma pasta "Inicializar" temporárias (não mexe no seu PC).
Rode com:  .venv\\Scripts\\python.exe tests\\smoke_app.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="katana-test-"))
os.environ["KATANA_DATA"] = str(TMP / "data")
os.environ["KATANA_STARTUP_DIR"] = str(TMP / "startup")
os.environ["KATANA_DEV"] = "1"
sys.path.insert(0, str(ROOT))

import win32con  # noqa: E402
import win32gui  # noqa: E402

from katana import app as kapp  # noqa: E402
from katana.core import logs, paths, single  # noqa: E402

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, bool(ok), detail))
    print(("  ok  " if ok else "FALHOU"), name, ("— " + detail) if detail else "", flush=True)


def wait(cond, timeout=8.0, step=0.1):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(step)
    return cond()


def js(app, code: str):
    return app.window.evaluate_js(code)


def js_call(app, expr: str, timeout=5.0):
    """Chama window.pywebview.api.* pela interface (igual a um clique) e espera a resposta."""
    js(app, f"window.__r = undefined; {expr}.then(r => window.__r = r, e => window.__r = 'ERR:' + e)")
    return wait(lambda: js(app, "window.__r"), timeout)


def hwnd_katana():
    found = []

    def cb(h, _):
        if win32gui.GetWindowText(h) == "Katana" and win32gui.GetClassName(h).startswith("WindowsForms"):
            found.append(h)
    win32gui.EnumWindows(cb, None)
    return found[0] if found else None


def driver(app: kapp.App) -> None:
    try:
        check("janela carregou", wait(lambda: app.loaded, 15))
        check("interface renderizou 3 módulos (2 em breve + teste)",
              wait(lambda: js(app, "document.querySelectorAll('.mod').length") == 3))
        ver = js(app, "document.querySelector('#ver').textContent")
        check("versão aparece", ver and ver.startswith("v0.1"), ver)
        soon = js(app, "document.querySelectorAll('.mod.soon').length")
        check("Microfone Limpo e Replay aparecem como 'em breve'", soon == 2, str(soon))

        # liga o módulo de teste pela interface
        js_call(app, "window.pywebview.api.set_module('demo', true)")
        demo = app.registry.modules["demo"]
        check("módulo liga", demo.running)
        time.sleep(2.3)
        st = js(app, "[...document.querySelectorAll('.mod')].find(e => e.querySelector('h3').textContent.includes('teste')).querySelector('.st').textContent")
        check("status ao vivo chega na interface", st and st.startswith("Ligado há") and not st.endswith(" 0 s"), st)
        check("card fica verde", js(app, "document.querySelectorAll('.mod.running').length") == 1)

        # erro ao ligar
        js_call(app, "window.pywebview.api.set_module('demo', false)")
        check("módulo desliga", not demo.running)
        js_call(app, "window.pywebview.api.set_module_setting('demo', 'fail', true)")
        js_call(app, "window.pywebview.api.set_module('demo', true)")
        check("falha ao ligar vira erro visível", demo.error and js(app, "document.querySelectorAll('.mod.error').length") == 1,
              demo.error)
        js_call(app, "window.pywebview.api.set_module_setting('demo', 'fail', false)")
        js_call(app, "window.pywebview.api.set_module('demo', true)")
        check("liga de novo depois de corrigir", demo.running and not demo.error)

        # iniciar com o Windows
        js_call(app, "window.pywebview.api.set_startup(true)")
        lnk = paths.STARTUP_LNK
        check("atalho de inicialização criado", lnk.exists(), str(lnk))
        if lnk.exists():
            import win32com.client
            s = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(lnk))
            check("atalho aponta para pythonw -m katana --tray",
                  s.TargetPath.lower().endswith("pythonw.exe") and "--tray" in s.Arguments, f"{s.TargetPath} {s.Arguments}")
        js_call(app, "window.pywebview.api.set_startup(false)")
        check("atalho removido", not lnk.exists())

        # botão X esconde em vez de fechar
        h = wait(hwnd_katana)
        check("janela visível", h and win32gui.IsWindowVisible(h))
        win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)
        check("X esconde a janela", wait(lambda: not win32gui.IsWindowVisible(h), 4))
        check("app continua rodando", not app.quitting and demo.running)

        # segunda instância: sai e traz a primeira de volta
        env = dict(os.environ)
        r = subprocess.run([sys.executable, "-m", "katana"], cwd=ROOT, env=env, timeout=30)
        check("segunda instância sai sozinha", r.returncode == 0, f"código {r.returncode}")
        check("primeira janela reaparece", wait(lambda: win32gui.IsWindowVisible(h), 5))

        # config salva
        app.config.flush()
        cfg = json.loads(paths.CONFIG.read_text(encoding="utf-8"))
        check("config lembra o módulo ligado", cfg["modules"]["demo"]["enabled"] is True)
        check("first_run desligado após a 1ª vez", cfg["app"]["first_run"] is False)
    except Exception as e:
        check("driver sem exceção", False, repr(e))
    finally:
        js(app, "window.pywebview.api.quit()")


def main() -> int:
    logs.setup()
    assert single.acquire(), "já existe um Katana aberto: feche antes de testar"
    app = kapp.App(tray_only=False)
    app._after_start = lambda: threading.Thread(target=driver, args=(app,), daemon=True).start()
    t0 = time.monotonic()
    app.run()
    check("Sair fecha o app", True, f"{time.monotonic() - t0:.1f}s de teste")
    log = (paths.LOGS / "katana.log").read_text(encoding="utf-8")
    check("log sem erro não tratado", "erro não tratado" not in log)
    bad = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(bad)}/{len(results)} ok  (dados de teste em {TMP})")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
