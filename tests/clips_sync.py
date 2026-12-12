"""Teste de sincronia dos Clipes, sem a sua tela e sem o seu som.

Imagem de teste pisca branca no começo de cada segundo cheio do relógio; o som de teste dá um clique no
mesmo instante (faixa "Som do PC") e meio segundo depois (faixa "Microfone"). O teste monta clipes de
verdade pelo mesmo caminho do módulo e mede no MP4 final a distância entre flash e clique.
Rode com:  .venv\\Scripts\\python.exe tests\\clips_sync.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

TMP = Path(tempfile.mkdtemp(prefix="katana-clips-"))
os.environ.update(KATANA_CLIPS_FAKE="1", KATANA_REPLAY_FAKE="sync", KATANA_CLIPBUF=str(TMP / "buf"))
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from katana.core import paths  # noqa: E402
from katana.modules.clips.recorder import VideoRing, build_clip  # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


def worker():
    p = subprocess.Popen([sys.executable, "-m", "katana", "--worker", "replay"], cwd=str(ROOT), env=os.environ,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)

    def cmd(t):
        p.stdin.write(t + "\n")
        p.stdin.flush()
        while True:
            line = p.stdout.readline().strip()
            if not line.startswith("lv"):
                return line
    return p, cmd


def video_flashes(mp4: Path) -> list[float]:
    r = subprocess.run([str(paths.FFMPEG), "-hide_banner", "-i", str(mp4), "-map", "0:v", "-vf",
                        "signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-", "-f", "null", "NUL"],
                       capture_output=True, text=True)
    pts = [float(x) for x in re.findall(r"pts_time:([\d.]+)", r.stdout)]
    y = [float(x) for x in re.findall(r"YAVG=([\d.]+)", r.stdout)]
    out = []
    for i in range(1, len(y)):
        if y[i] > 200 and y[i - 1] < 200:
            out.append(pts[i])
    return out


def audio_clicks(mp4: Path, idx: int) -> list[float]:
    r = subprocess.run([str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-i", str(mp4), "-map", f"0:a:{idx}",
                        "-ac", "1", "-ar", "48000", "-f", "s16le", "-"], capture_output=True)
    a = np.abs(np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768)
    out, last = [], -10**9
    for i in np.flatnonzero(a > 0.05):
        if i - last > 4800:
            out.append(i / 48000)
        last = i
    return out


def pair(vf, ac, shift=0.0):
    """Para cada flash, o clique mais perto (descontando o deslocamento esperado). Devolve as diferenças."""
    d = []
    for v in vf:
        if ac:
            c = min(ac, key=lambda a: abs(a - shift - v))
            if abs(c - shift - v) < 0.4:
                d.append(c - shift - v)
    return d


ring = VideoRing()
p, cmd = worker()
cmd("mic padrão")
ring.start(fps=60, quality="media", keep_secs=20)
time.sleep(4)
check("gravação rodando com o codificador da placa", ring.alive and ring.segs, f"{ring.encoder}, {len(ring.segs)} pedaços")

results = []
for n, (wait, secs) in enumerate([(3, 5), (6, 12)], start=1):
    time.sleep(wait)
    t_end = time.time()
    t0 = time.perf_counter()
    segs = ring.take(t_end, secs)
    v0 = segs[0].t0
    dur_v = min(t_end, segs[-1].t1) - v0
    r = cmd(f"tracks {v0:.6f} {v0 + dur_v:.6f} 1.0 {TMP / 'pc.wav'}|{TMP / 'mic.wav'}")
    out = TMP / f"clip{n}.mp4"
    dur = build_clip(segs, t_end, str(TMP / "pc.wav"), str(TMP / "mic.wav"), out)
    took = time.perf_counter() - t0
    probe = json.loads(subprocess.run([str(paths.FFPROBE), "-v", "error", "-show_streams", "-of", "json", str(out)],
                                      capture_output=True, text=True).stdout)
    kinds = [(s["codec_type"], s.get("tags", {}).get("handler_name", "") if s["codec_type"] == "audio" else "")
             for s in probe["streams"]]
    vf, pcc, mcc = video_flashes(out), audio_clicks(out, 0), audio_clicks(out, 1)
    d_pc, d_mic = pair(vf, pcc), pair(vf, mcc, 0.5)
    print(f"  info  clipe {n}: pediu {secs} s, saiu {dur:.2f} s em {took:.2f} s · flashes {len(vf)} · "
          f"cliques PC {len(pcc)} · mic {len(mcc)} · {out.stat().st_size / 1e6:.1f} MB")
    print(f"  info  atraso som-imagem (ms): PC {[round(x * 1000) for x in d_pc]}  mic {[round(x * 1000) for x in d_mic]}")
    check(f"clipe {n}: 1 vídeo + faixas 'Som do PC' e 'Microfone'",
          kinds == [("video", ""), ("audio", "Som do PC"), ("audio", "Microfone")], kinds)
    check(f"clipe {n}: duração ≈ pedida (até +1 s)", secs - 0.1 <= dur <= secs + SEG_TOL if (SEG_TOL := 1.1) else 0, f"{dur:.2f}")
    check(f"clipe {n}: salvou rápido", took < 3, f"{took:.2f} s")
    check(f"clipe {n}: todo flash tem seu clique", len(d_pc) == len(vf) >= secs - 1 and len(d_mic) >= len(vf) - 1,
          f"{len(vf)} flashes")
    worst = max([abs(x) for x in d_pc + d_mic] or [9])
    check(f"clipe {n}: som e imagem juntos (até 20 ms)", worst <= 0.020, f"pior {worst * 1000:.0f} ms")
    spread = max(d_pc + d_mic) - min(d_pc + d_mic) if d_pc else 9
    check(f"clipe {n}: atraso constante (não escorrega)", spread <= 0.005, f"variação {spread * 1000:.1f} ms")
    results.append(worst)

time.sleep(14)
check("só guarda os últimos ~20 s (pedaços antigos saem da lista)", ring.buffered <= 24, f"{ring.buffered:.1f} s")
n_files = len(list((TMP / "buf").glob("*.ts")))
check("pasta temporária não cresce sem parar", n_files <= 20 + 3 + 30 + 1, f"{n_files} arquivos")
ring.stop()
p.stdin.write("quit\n")
p.stdin.flush()
p.wait(5)
check("desligar apaga os pedaços", not (TMP / "buf").exists())
print("\nRESULTADO:", "OK" if ok else "FALHOU", f"(arquivos de teste em {TMP})")
sys.exit(0 if ok else 1)
