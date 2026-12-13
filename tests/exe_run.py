"""Abre o dist\\Katana\\Katana.exe de verdade (dados temporários, sem tocar som, replay sintético),
com os módulos ligados, tira um print da janela e fecha. Rode com o Python da .venv."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil
import win32con
import win32gui
import win32process
from PIL import ImageGrab

ROOT = Path(__file__).resolve().parents[1]
EXE = Path(os.environ.get("KATANA_EXE") or ROOT / "dist" / "Katana" / "Katana.exe")   # ex.: dist\v02\Katana\Katana.exe
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp())
TMP = Path(tempfile.mkdtemp(prefix="katana-exe-"))
ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


data = TMP / "data"
data.mkdir()
(data / "config.json").write_text(json.dumps({
    "app": {"open_on_start": True, "first_run": False},
    "modules": {"clean_mic": {"enabled": True}, "replay": {"enabled": True, "beep": False},
                "audio_profiles": {"enabled": True}, "clips": {"enabled": True, "beep": False}},
}), encoding="utf-8")
env = dict(os.environ, KATANA_DATA=str(data), KATANA_STARTUP_DIR=str(TMP / "startup"), KATANA_INSTANCE="-exe",
           KATANA_NULL_OUT="1", KATANA_REPLAY_FAKE="1", KATANA_REPLAYS=str(TMP / "replays"), KATANA_AUDIODEV_FAKE="1",
           KATANA_CLIPS_FAKE="1", KATANA_CLIPBUF=str(TMP / "clipbuf"), KATANA_CLIPS=str(TMP / "clips"))
t0 = time.time()
p = subprocess.Popen([str(EXE)], env=env)


def window():
    found = []

    def cb(h, _):
        if win32gui.IsWindowVisible(h) and win32gui.GetWindowText(h) == "Katana" \
                and win32process.GetWindowThreadProcessId(h)[1] == p.pid:
            found.append(h)
    win32gui.EnumWindows(cb, None)
    return found[0] if found else None


h = None
while time.time() - t0 < 30 and not h:
    time.sleep(0.3)
    h = window()
check("janela do Katana.exe abriu", h, f"{time.time() - t0:.1f} s")
LOGF = data / "logs" / "katana.log"
need = ("módulo clean_mic ligado", "módulo replay ligado", "módulo audio_profiles ligado", "módulo clips ligado")
t1 = time.time()
while time.time() - t1 < 20:                       # os módulos ligam um depois do outro: espera até 20 s
    log = LOGF.read_text(encoding="utf-8") if LOGF.exists() else ""
    if all(n in log for n in need) or "Traceback" in log:
        break
    time.sleep(0.5)
time.sleep(2)
log = LOGF.read_text(encoding="utf-8")
print(f"  info  módulos ligados em {time.time() - t1:.1f} s depois da janela")
check("log diz 'empacotado'", "empacotado" in log)
check("Microfone Limpo ligou", "módulo clean_mic ligado" in log)
check("Replay ligou", "módulo replay ligado" in log)
check("Perfis de Áudio ligou", "módulo audio_profiles ligado" in log)
check("Clipes ligou (FFmpeg gravando)", "módulo clips ligado" in log and any(k.name().lower() == "ffmpeg.exe" for k in psutil.Process(p.pid).children(recursive=True)))
kids = psutil.Process(p.pid).children(recursive=True)
check("worker do replay rodando", any("--worker" in " ".join(k.cmdline()) for k in kids), [k.name() for k in kids])
bad = "Traceback" in log or "não ligou" in log
check("sem erro no log", not bad)
if bad:
    print("---- log ----\n" + log[-3000:])
if h and not os.environ.get("KATANA_SEM_PRINT"):      # o print pega a área da tela: pule se tiver algo seu por cima
    OUT.mkdir(parents=True, exist_ok=True)
    win32gui.ShowWindow(h, win32con.SW_RESTORE)
    time.sleep(0.8)
    l, t, r, b = win32gui.GetClientRect(h)
    x, y = win32gui.ClientToScreen(h, (0, 0))
    ImageGrab.grab((x, y, x + r, y + b), all_screens=True).save(OUT / "exe-janela.png")
    print("print:", OUT / "exe-janela.png")
def uss(proc):
    try:
        return proc.memory_full_info().uss   # memória só dele (sem contar DLLs compartilhadas)
    except Exception:
        return proc.memory_info().rss


main = uss(psutil.Process(p.pid))
worker = sum(uss(k) for k in kids if "--worker" in " ".join(k.cmdline()))
web = sum(uss(k) for k in kids if k.name().lower().startswith("msedgewebview2"))
print(f"  info  memória própria: Katana {main / 1e6:.0f} MB · worker do replay {worker / 1e6:.0f} MB · "
      f"janela (WebView2) {web / 1e6:.0f} MB")
if h:
    win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)   # fechar = esconder na bandeja
    time.sleep(4)
    kids = psutil.Process(p.pid).children(recursive=True)
    web2 = sum(uss(k) for k in kids if k.name().lower().startswith("msedgewebview2"))
    print(f"  info  com a janela escondida: WebView2 {web2 / 1e6:.0f} MB")
for k in kids:
    k.kill()
p.kill()
p.wait(5)
time.sleep(1)
check("nenhum processo do teste sobrou", not [k for k in kids if k.is_running()] and p.poll() is not None)
print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
