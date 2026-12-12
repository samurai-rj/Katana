"""Teste do Replay de Áudio sem gravar áudio de verdade.

1. worker em modo sintético (bipes): salva MP3 e WAV e confere duração/conteúdo
2. worker de verdade: só confere que a memória enche e os níveis chegam (NÃO salva nada)
3. atalho global: registra, simula o aperto, recusa duplicado
Rode com:  .venv\\Scripts\\python.exe tests\\replay_test.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


class Worker:
    def __init__(self, fake: bool):
        env = dict(os.environ)
        if fake:
            env["KATANA_REPLAY_FAKE"] = "1"
        else:
            env.pop("KATANA_REPLAY_FAKE", None)
        self.p = subprocess.Popen([sys.executable, "-m", "katana", "--worker", "replay"], cwd=ROOT, env=env,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
        self.lv, self.replies, self.logs = None, [], []
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.p.stdout:
            line = line.strip()
            if line.startswith("lv "):
                self.lv = [float(v) for v in line[3:].split()]
            elif line.startswith("log "):
                self.logs.append(line)
            else:
                self.replies.append(line)

    def cmd(self, text, timeout=20):
        n = len(self.replies)
        self.p.stdin.write(text + "\n")
        self.p.stdin.flush()
        end = time.time() + timeout
        while time.time() < end and len(self.replies) == n:
            time.sleep(0.05)
        return self.replies[-1] if len(self.replies) > n else "timeout"

    def close(self):
        try:
            self.p.stdin.write("quit\n")
            self.p.stdin.flush()
            self.p.wait(3)
        except Exception:
            self.p.kill()


print("1) worker sintético")
tmp = Path(tempfile.mkdtemp(prefix="katana-replay-"))
w = Worker(fake=True)
w.cmd("mic qualquer")
time.sleep(3.2)
check("memória enchendo", w.lv and w.lv[0] >= 2.5, w.lv)
r = w.cmd(f"dump 2 1 1.00 {tmp / 'a b.mp3'}")
check("dump MP3 responde ok", r.startswith("ok"), r)
if (tmp / "a b.mp3").exists():
    x, sr = sf.read(tmp / "a b.mp3")
    dur = len(x) / sr
    check("MP3 com ~2 s, estéreo, 48 kHz", 1.8 < dur < 2.3 and x.shape[1] == 2 and sr == 48000, f"{dur:.2f}s {x.shape} {sr}")
    spec = np.abs(np.fft.rfft(x[:, 0]))
    f = np.fft.rfftfreq(len(x), 1 / sr)
    has = lambda hz: spec[(f > hz - 15) & (f < hz + 15)].max() > 20 * np.median(spec)  # noqa: E731
    check("tem o som do PC (440 Hz) e a voz (220 Hz)", has(440) and has(220))
    check("MP3 pequeno (cabe no Discord: 60 s ~1 MB)", (tmp / "a b.mp3").stat().st_size < 60_000,
          f"{(tmp / 'a b.mp3').stat().st_size} bytes para 2 s")
r = w.cmd(f"dump 1 0 1.00 {tmp / 'b.wav'}")
x, sr = sf.read(tmp / "b.wav")
spec = np.abs(np.fft.rfft(x[:, 0]))
f = np.fft.rfftfreq(len(x), 1 / sr)
check("sem a voz quando 'incluir minha voz' está desligado",
      spec[(f > 205) & (f < 235)].max() < 0.05 * spec[(f > 425) & (f < 455)].max())
r = w.cmd(f"dump 200 1 1.50 {tmp / 'c.wav'}")
x, sr = sf.read(tmp / "c.wav")
check("pede mais do que tem: entrega o que tem, sem estourar", r.startswith("ok") and np.max(np.abs(x)) <= 0.99,
      f"{r} pico {np.max(np.abs(x)):.3f}")
w.close()
check("worker fecha com 'quit'", w.p.poll() is not None)
for p in tmp.iterdir():
    p.unlink()
tmp.rmdir()

print("2) worker de verdade (só níveis, nada é salvo)")
w = Worker(fake=False)
w.cmd("mic -")
time.sleep(4)
check("captura do som do PC enchendo a memória", w.lv and w.lv[0] >= 3.0, w.lv)
check("sem erros de captura", not w.logs, w.logs[:2])
w.p.stdin.close()   # simula o Katana fechando: o worker tem que sair sozinho
try:
    w.p.wait(4)
except subprocess.TimeoutExpired:
    pass
check("worker sai sozinho quando o Katana fecha", w.p.poll() is not None)
if w.p.poll() is None:
    w.p.kill()

print("3) atalho global")
from katana.core.hotkeys import hotkeys  # noqa: E402

hit = threading.Event()
combo = "ctrl+alt+f9"
try:
    hid = hotkeys.register(combo, hit.set)
    check("registra o atalho", True, combo)
    hotkeys.simulate(hid)
    check("aperto do atalho chama o replay", hit.wait(2))
    try:
        hotkeys.register(combo, lambda: None)
        check("recusa atalho já em uso", False)
    except RuntimeError as e:
        check("recusa atalho já em uso, com mensagem clara", "já está sendo usado" in str(e), e)
    hotkeys.unregister(hid)
    hid2 = hotkeys.register(combo, lambda: None)
    check("depois de soltar, dá para registrar de novo", True)
    hotkeys.unregister(hid2)
except RuntimeError as e:
    check("registra o atalho", False, e)

print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
