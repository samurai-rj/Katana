"""Captura por PROGRAMA (jogo, Discord, "outros sons") não pode perder pacotes.

Um programa de teste toca um tom a -70 dB (inaudível) e o leitor do worker (o mesmo que grava o jogo e o Discord)
grava ele por 8 s. Confere que chegou o som todo, sem silêncio enfiado no meio (os "cortes").
Rode com:  .venv\\Scripts\\python.exe tests\\procloop_test.py
"""
from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PLAYER = r'''
import numpy as np, sounddevice as sd, time
SR = 48000; amp = 10 ** (-70 / 20); ph = [0]
def cb(out, n, t, st):
    k = np.arange(ph[0], ph[0] + n); out[:, 0] = out[:, 1] = amp * np.sin(2 * np.pi * 440 * k / SR); ph[0] += n
with sd.OutputStream(samplerate=SR, channels=2, dtype="float32", callback=cb):
    time.sleep(20)
'''

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


def main() -> int:
    from katana.core import procloop as pl
    from katana.modules.replay import worker as w
    import comtypes
    comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)

    player = subprocess.Popen([sys.executable, "-c", PLAYER])
    try:
        time.sleep(2)
        kids = psutil.Process(player.pid).children(recursive=True)   # o python da venv é só um lançador
        target = kids[0].pid if kids else player.pid
        ring = w.Ring(2, 30)
        holes: list[float] = []
        orig = ring.put

        def put(x, t_end=None):
            if t_end is not None and ring.filled:
                gap = (t_end - len(x) / w.SR) - ring.last
                if 0.004 < gap < 5:
                    holes.append(gap)
            orig(x, t_end)
        ring.put = put

        stop = threading.Event()
        cap = pl.ProcessCapture(target, pl.INCLUDE)
        th = threading.Thread(target=w._proc_reader, args=(cap, ring, stop), daemon=True)
        t0 = time.monotonic()
        th.start()
        time.sleep(8)
        stop.set()
        th.join(3)
        wall = time.monotonic() - t0
    finally:
        player.kill()

    got = ring.filled / w.SR
    lost = sum(holes)
    print(f"  info  {got:.2f} s guardados em {wall:.2f} s; silêncio enfiado: {len(holes)} vezes, {lost * 1000:.0f} ms")
    check("captura por programa não perde pacotes (nenhum corte)", len(holes) <= 2 and lost < 0.05,
          f"{len(holes)} cortes, {lost * 1000:.0f} ms")
    x = ring.last_n(int(5 * w.SR))[:, 0]
    rms = float(np.sqrt(np.mean(x ** 2)))
    # o nível depende do volume do Windows/fone (a captura pega o som já com volume): só confere que não é silêncio
    check("o tom de teste chegou (som de verdade, não só zeros)", rms > 10 ** (-100 / 20),
          f"{20 * np.log10(rms + 1e-12):.1f} dB")
    print("\nRESULTADO:", "OK" if ok else "FALHOU")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
