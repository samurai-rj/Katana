"""Modo Jogo pausando programas DE VERDADE, mas só programas de teste criados aqui (cópias do Python gastando CPU).
Nada seu é pausado. O jogo é de mentira (nenhuma janela abre).
Rode com:  .venv\\Scripts\\python.exe tests\\game_pause_test.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="katana-pause-"))
os.environ["KATANA_DATA"] = str(TMP / "data")
os.environ["KATANA_AUDIODEV_FAKE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import psutil  # noqa: E402
from katana.core import procloop  # noqa: E402,F401
from katana.core import suspend  # noqa: E402
from katana.core.config import Config  # noqa: E402
from katana.core.modules import Module, Registry  # noqa: E402
from katana.modules import game_mode as gm  # noqa: E402
from katana.modules.audio_profiles import AudioProfiles  # noqa: E402

ok = True
kids: list[subprocess.Popen] = []


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


# ---- programa de teste: cópia do Python com outro nome (o Python de verdade nunca é pausado)
base = Path(sys.base_prefix)
BIN = TMP / "bin"
BIN.mkdir()
for f in base.glob("*.dll"):
    shutil.copy2(f, BIN / f.name)
shutil.copy2(base / "python.exe", BIN / "katanabusy.exe")
shutil.copy2(base / "python.exe", BIN / "katananovo.exe")
ENV = dict(os.environ, PYTHONHOME=str(base))
LOOP = "import time\nwhile True:\n    t = time.perf_counter()\n    while time.perf_counter() - t < 0.01: pass\n    time.sleep(0.005)"


def spawn(exe="katanabusy.exe") -> psutil.Process:
    p = subprocess.Popen([str(BIN / exe), "-c", LOOP], env=ENV, creationflags=subprocess.CREATE_NO_WINDOW)
    kids.append(p)
    return psutil.Process(p.pid)


def busy(pr: psutil.Process, secs=0.6) -> float:
    """segundos de CPU gastos em 'secs' (0 = parado)."""
    a = pr.cpu_times()
    time.sleep(secs)
    b = pr.cpu_times()
    return (b.user + b.system) - (a.user + a.system)


try:
    a1, a2 = spawn(), spawn()
    time.sleep(1.0)
    check("programas de teste rodando e gastando CPU", busy(a1) > 0.05 and busy(a2) > 0.05)

    # ---- o motor
    suspend.suspend(a1.pid)
    check("pausar: o programa para de usar CPU", busy(a1) < 0.01)
    suspend.resume(a1.pid)
    check("retomar: volta de onde parou", busy(a1) > 0.05)
    check("nunca pausa o Windows nem o Katana", bool(suspend.blocked("svchost.exe")) and bool(suspend.blocked("katana.exe"))
          and bool(suspend.blocked("qualquer.exe", r"C:\Windows\System32\qualquer.exe")) and not suspend.blocked("chrome.exe"))
    try:
        suspend.suspend(4)                          # processo "System": o Windows não deixa
        check("processo do sistema: o Windows recusa", False)
    except PermissionError:
        check("processo do sistema: o Windows recusa (e o Katana avisa)", True)

    # ---- no Modo Jogo
    class Stub(Module):
        pass

    class Overlay(Stub):
        id, name = "fps_overlay", "Overlay de FPS"

    class Clips(Stub):
        id, name = "clips", "Clipes"

    GAME = {"now": None, "alive": set()}
    gm.GameMode.detect = staticmethod(lambda *a: GAME["now"])
    gm.GameMode.alive = staticmethod(lambda pid: pid in GAME["alive"])
    cfg = Config()
    reg = Registry(cfg, [Clips, AudioProfiles, Overlay, gm.GameMode])
    g = reg.modules["game_mode"]
    reg.set_enabled("game_mode", True)
    reg.set_setting("game_mode", "overlay", False)

    v = g.settings()[3]["value"]
    check("lista de programas abertos para escolher inclui o de teste",
          any(o["exe"] == "katanabusy.exe" for o in v["options"]), [o["exe"] for o in v["options"]][:8])
    check("e não oferece programas do Windows", not any(o["exe"] in ("svchost.exe", "explorer.exe", "dwm.exe")
                                                       for o in v["options"]))
    reg.set_setting("game_mode", "app_add", "katanabusy.exe")
    for bad, why in (("svchost.exe", "Windows"), ("python.exe", "Katana")):
        try:
            reg.set_setting("game_mode", "app_add", bad)
            check(f"recusa {bad}", False)
        except ValueError as e:
            check(f"recusa {bad} ({why})", why in str(e), e)
    row = g.settings()[3]["value"]["picked"][0]
    check("escolhido aparece com estado", row["name"] == "katanabusy" and row["info"].startswith("aberto · 2 processos"), row)
    check("Discord avisa que a call cai", "call do Discord cai" in suspend.WARN["discord.exe"])

    GAME["now"] = (9999, "FiveM_b3889_GTAProcess.exe")
    GAME["alive"].add(9999)
    g.tick()
    s = g.session
    check("entrou no jogo e pausou os 2 processos", s and len(s["paused"]) == 2, s and s["paused"])
    check("os dois pararam de usar CPU", busy(a1) < 0.01 and busy(a2) < 0.01)
    st = g.status()[0]
    check("status diz o que pausou e quanto de CPU liberou", "pausou katanabusy (−" in st and "% de CPU)" in st, st)
    now = g.settings()[3]["value"]["now"]
    check("quadro 'Pausado agora' com processos, CPU e memória",
          now and now[0]["name"] == "katanabusy" and now[0]["text"].startswith("2 processos,") and "parados" in now[0]["text"], now)
    check("ficou anotado para retomar se o Katana cair", len(cfg.module("game_mode")["pending"]["paused"]) == 2)
    check("menu da bandeja oferece retomar", g.tray_items() and g.tray_items()[0][0] == "Retomar katanabusy agora")
    try:
        reg.set_setting("game_mode", "app_add", "fivem_chromebrowser.exe")
        check("recusa pausar parte do jogo (FiveM_...)", False)
    except ValueError as e:
        check("recusa pausar parte do jogo (FiveM_...)", "jogo" in str(e), e)

    a3 = spawn()                                     # abriu durante o jogo: foi você, não pausa
    time.sleep(0.8)
    g.tick()
    check("programa aberto durante o jogo não é pausado", busy(a3) > 0.05)

    reg.set_setting("game_mode", "resume_now", True)
    check("'Retomar agora' retoma na hora", busy(a1) > 0.05 and busy(a2) > 0.05 and not g.session["paused"])
    check("e o status conta", "retomou katanabusy antes do fim" in g.status()[0], g.status())
    GAME["alive"].discard(9999)
    GAME["now"] = None
    g.tick()
    check("jogo fecha sem pausar de novo nem travar", g.session is None and busy(a1) > 0.05)

    # ---- fim normal do jogo retoma
    GAME["now"] = (9998, "FiveM_b3889_GTAProcess.exe")
    GAME["alive"].add(9998)
    g.tick()
    check("(pausou de novo no jogo seguinte)", busy(a1) < 0.01 and busy(a3) < 0.01)
    GAME["alive"].discard(9998)
    GAME["now"] = None
    g.tick()
    check("jogo fechou: todos voltam", busy(a1) > 0.05 and busy(a2) > 0.05 and busy(a3) > 0.05)
    check("status conta que voltou", "voltou katanabusy" in g.status()[0], g.status())

    # ---- desligar o Modo Jogo / sair do Katana no meio retoma
    GAME["now"] = (9997, "FiveM_b3889_GTAProcess.exe")
    GAME["alive"].add(9997)
    g.tick()
    reg.stop_all()
    check("sair do Katana no meio do jogo: retoma tudo", busy(a1) > 0.05 and busy(a2) > 0.05)

    # ---- Katana caiu no meio: a próxima abertura retoma
    reg.set_enabled("game_mode", True)
    g.tick()
    check("(pausado, e o Katana 'cai' agora)", busy(a1) < 0.01)
    g._stop.set()                                    # "caiu": a cópia antiga some sem desfazer nada
    g.session = None
    g.running = False
    cfg2 = Config()
    reg2 = Registry(cfg2, [Clips, AudioProfiles, Overlay, gm.GameMode])
    GAME["alive"].discard(9997)
    GAME["now"] = None
    reg2.start_saved()
    check("Katana aberto de novo: retoma o que ficou pausado", busy(a1) > 0.05 and busy(a2) > 0.05 and busy(a3) > 0.05)
    reg2.stop_all()

    # ---- número reaproveitado por outro programa: não mexe
    suspend.suspend(a2.pid)
    fake = {"paused": [{"pid": a2.pid, "name": "katanabusy.exe", "ct": a2.create_time() - 100}]}
    g._resume(fake)
    check("processo com o mesmo número mas outro horário: não retoma (não é o mesmo)", busy(a2) < 0.01)
    suspend.resume(a2.pid)
    # ---- programa que não deu para pausar aparece como aviso
    sess = {"pid": 1, "key": "fivem_gtaprocess.exe", "name": "FiveM", "notes": [], "turned_on": [], "audio": None,
            "applied": None, "paused": [], "paused_info": [], "paused_text": "", "pause_fail": []}
    orig = suspend.suspend
    suspend.suspend = lambda pid: (_ for _ in ()).throw(PermissionError("o Windows não deixa"))
    g._pause_apps(sess)
    suspend.suspend = orig
    check("se o Windows não deixar pausar, avisa e não marca como pausado",
          not sess["paused"] and sess["pause_fail"] and "o Windows não deixa" in sess["pause_fail"][0], sess["pause_fail"])
    g._resume(sess)

    # ---- retomar falhou: não pode esquecer o programa congelado
    reg.set_enabled("game_mode", True)
    GAME["now"] = (9996, "FiveM_b3889_GTAProcess.exe")
    GAME["alive"].add(9996)
    g.tick()
    check("(pausou no jogo)", busy(a1) < 0.01 and len(g.session["paused"]) >= 2)
    orig_r, shown = suspend.resume, []
    suspend.resume = lambda pid: (_ for _ in ()).throw(OSError(5, "acesso negado agora"))
    orig_show = gm.notify.show
    gm.notify.show = lambda msg: shown.append(msg)
    GAME["alive"].discard(9996)
    GAME["now"] = None
    g.tick()
    pend = cfg.module("game_mode").get("pending") or {}
    check("jogo fechou mas retomar falhou: o programa continua anotado para retomar",
          g.session is None and len(pend.get("paused") or []) >= 2, pend)
    check("e avisa que não conseguiu retomar", any("não consegui retomar" in m for m in shown), shown)
    suspend.resume = orig_r
    g._retry_at = 0
    g.tick()
    check("na tentativa seguinte retoma de verdade e limpa o pendente",
          busy(a1) > 0.05 and busy(a2) > 0.05 and busy(a3) > 0.05 and "pending" not in cfg.module("game_mode"),
          cfg.module("game_mode").get("pending"))
    gm.notify.show = orig_show
    reg.stop_all()
finally:
    for p in kids:
        try:
            suspend.resume(p.pid)
        except Exception:  # noqa: BLE001
            pass
        p.kill()
    time.sleep(0.3)
    shutil.rmtree(TMP, ignore_errors=True)

left = [p.pid for p in kids if psutil.pid_exists(p.pid) and psutil.Process(p.pid).status() != psutil.STATUS_ZOMBIE]
check("nenhum programa de teste sobrou", not left, left)
print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
