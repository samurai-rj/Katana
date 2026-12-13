"""Centro de áudio: Replay e Clipes dividindo UM processo de captura (som sintético, nada de áudio de verdade).
Rode com:  .venv\\Scripts\\python.exe tests\\audiohub_test.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["KATANA_REPLAY_FAKE"] = "1"            # o processo gera bipes em vez de capturar
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import psutil  # noqa: E402
from katana.core import audiohub  # noqa: E402

ok = True
TMP = Path(tempfile.mkdtemp(prefix="katana-hub-"))


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


def workers() -> list[psutil.Process]:
    out = []
    for k in psutil.Process().children(recursive=True):
        try:
            if "--worker" in " ".join(k.cmdline()):
                out.append(k)
        except psutil.NoSuchProcess:
            pass
    # o python da .venv abre um "lançador" + o processo de verdade: conta só quem tem pai também worker? não:
    # conta os que NÃO têm filho worker (o de verdade)
    return [w for w in out if not any("--worker" in " ".join(c.cmdline()) for c in w.children())]


def wait(fn, secs=8.0):
    t = time.time()
    while time.time() - t < secs:
        if fn():
            return True
        time.sleep(0.2)
    return False


pool = audiohub.pool
pings = {"replay": 0, "clips": 0}
note = lambda k: lambda: pings.__setitem__(k, pings[k] + 1)  # noqa: E731

a = pool.join("replay", keep=32, mic="", games=False, notify=note("replay"))
check("Replay abre a captura", a.alive and len(workers()) == 1, len(workers()))
b = pool.join("clips", keep=124, mic="", games=True, notify=note("clips"))
check("Clipes com o mesmo mic entra no MESMO processo", b is a and len(workers()) == 1, len(workers()))
check("guarda o maior tempo e separa jogo/Discord", a.sent == {"keep": 124, "mic": "", "games": True}, a.sent)
time.sleep(1.5)
r = a.cmd(f"dump 1 1 1.00 {TMP / 'r.wav'}")
check("Replay salva pelo processo dividido", r.startswith("ok") and (TMP / "r.wav").exists(), r)

c = pool.join("clips", keep=124, mic="Outro mic", games=True, notify=note("clips"))
check("mic diferente: Clipes vai para outro processo", c is not a and len(workers()) == 2 and len(pool.hubs) == 2,
      len(workers()))
check("o do Replay volta a guardar só o dele, sem separar jogo", a.sent == {"keep": 32, "mic": "", "games": False},
      a.sent)
d = pool.join("clips", keep=124, mic="", games=True, notify=note("clips"))
check("mic igual de novo: volta a dividir (sobra 1 processo)", d is a and wait(lambda: len(workers()) == 1),
      len(workers()))

old = a.proc.pid
psutil.Process(old).kill()
for w in psutil.Process().children(recursive=True):        # o processo de verdade, filho do lançador da .venv
    try:
        if "--worker" in " ".join(w.cmdline()) and w.ppid() == old:
            w.kill()
    except psutil.NoSuchProcess:
        pass
check("se cair, reabre sozinho", wait(lambda: a.alive and a.proc.pid != old), a.proc and a.proc.pid)
check("e manda de novo o que os dois pediram", wait(lambda: a.sent == {"keep": 124, "mic": "", "games": True}), a.sent)
check("avisa os dois módulos", pings["replay"] > 0 and pings["clips"] > 0, pings)

pool.leave("clips")
check("Clipes sai: para de separar jogo/Discord e volta ao tempo do Replay", a.sent["games"] is False and
      a.sent["keep"] == 32 and a.alive, a.sent)
pool.leave("replay")
check("ninguém usando: processo fecha", wait(lambda: not workers()) and not pool.hubs, len(workers()))

print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
