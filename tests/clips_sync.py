"""Teste de sincronia dos Clipes, sem a sua tela e sem o seu som.

Imagem de teste pisca branca no começo de cada segundo cheio do relógio; o som de teste dá um clique no
mesmo instante (som do PC), meio segundo depois (microfone) e, com o "jogo de teste" ligado, 0,25 s depois
num volume bem baixo (faixa "Jogo", que o volume automático tem que levantar) e, com o "Discord de teste",
0,75 s depois em 2500 Hz (faixa "Discord"). O teste monta clipes de verdade pelo mesmo caminho do módulo e
mede no MP4 final a distância entre flash e clique, e se um som vaza na faixa do outro.
Clipe 1: sem jogo (Tudo junto, Som do PC, Microfone). Clipe 2: com jogo e Discord (Tudo junto, Jogo, Discord,
Outros sons, Microfone).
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
            if not line.startswith(("lv", "game ", "log ", "discord ")):
                return line
    return p, cmd


def audio_list(parts: list[str]) -> list[tuple[str, str]]:
    """As faixas na mesma ordem e com os mesmos nomes que o módulo Clipes usa."""
    has_game, has_discord = parts[5] == "1", len(parts) >= 8 and parts[7] == "1"
    a = [(str(TMP / "mix.wav"), "Tudo junto")]
    if has_game:
        a.append((str(TMP / "game.wav"), "Jogo"))
    if has_discord:
        a.append((str(TMP / "discord.wav"), "Discord"))
    a.append((str(TMP / "other.wav"), "Outros sons" if has_game or has_discord else "Som do PC"))
    a.append((str(TMP / "mic.wav"), "Microfone"))
    return a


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


def audio_clicks(mp4: Path, idx: int, thr: float = 0.05) -> list[float]:
    r = subprocess.run([str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-i", str(mp4), "-map", f"0:a:{idx}",
                        "-ac", "1", "-ar", "48000", "-f", "s16le", "-"], capture_output=True)
    a = np.abs(np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768)
    out, last = [], -10**9
    for i in np.flatnonzero(a > thr):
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
for n, (wait, secs) in enumerate([(3, 5), (14, 12)], start=1):
    if n == 2:
        check("liga a separação do jogo", cmd("games 1") == "ok")
    time.sleep(wait)
    t_end = time.time()
    t0 = time.perf_counter()
    segs = ring.take(t_end, secs)
    v0 = segs[0].t0
    dur_v = min(t_end, segs[-1].t1) - v0
    r = cmd(f"tracks {v0:.6f} {v0 + dur_v:.6f} 1.0 {TMP} 1")
    parts = r.split()
    has_game = parts[5] == "1"
    audio = audio_list(parts)
    out = TMP / f"clip{n}.mp4"
    dur = build_clip(segs, t_end, audio, out)
    took = time.perf_counter() - t0
    probe = json.loads(subprocess.run([str(paths.FFPROBE), "-v", "error", "-show_streams", "-of", "json", str(out)],
                                      capture_output=True, text=True).stdout)
    kinds = [(s["codec_type"], s.get("tags", {}).get("handler_name", "") if s["codec_type"] == "audio" else "")
             for s in probe["streams"]]
    names = [k[1] for k in kinds if k[0] == "audio"]
    vf = video_flashes(out)
    pcc, mcc = audio_clicks(out, names.index("Outros sons" if has_game else "Som do PC")), audio_clicks(out, names.index("Microfone"))
    # o jogo de teste toca 25x mais baixo que os outros sons e, com o ganho único do som do PC, continua mais baixo
    # no clipe (como a pessoa ouviu): os cliques dele são achados com um limiar menor
    gcc = audio_clicks(out, names.index("Jogo"), 0.005) if has_game else []
    dcc = audio_clicks(out, names.index("Discord")) if "Discord" in names else []
    mixc = audio_clicks(out, 0, 0.005)
    d_pc, d_mic, d_g, d_d = pair(vf, pcc), pair(vf, mcc, 0.5), pair(vf, gcc, 0.25), pair(vf, dcc, 0.75)
    print(f"  info  clipe {n}: pediu {secs} s, saiu {dur:.2f} s em {took:.2f} s · flashes {len(vf)} · "
          f"cliques PC {len(pcc)} · mic {len(mcc)} · jogo {len(gcc)} · tudo junto {len(mixc)} · "
          f"{out.stat().st_size / 1e6:.1f} MB · volume auto {parts[2:5]}")
    print(f"  info  atraso som-imagem (ms): PC {[round(x * 1000) for x in d_pc]}  mic {[round(x * 1000) for x in d_mic]}"
          f"  jogo {[round(x * 1000) for x in d_g]}  discord {[round(x * 1000) for x in d_d]}")
    want = ["Tudo junto", "Jogo", "Discord", "Outros sons", "Microfone"] if n == 2 else \
        ["Tudo junto", "Som do PC", "Microfone"]
    check(f"clipe {n}: 1 vídeo + faixas {want}", kinds == [("video", "")] + [("audio", w) for w in want], kinds)
    check(f"clipe {n}: duração ≈ pedida (até +1 s)", secs - 0.1 <= dur <= secs + 1.1, f"{dur:.2f}")
    check(f"clipe {n}: salvou rápido", took < 3, f"{took:.2f} s")
    check(f"clipe {n}: todo flash tem seu clique", len(d_pc) == len(vf) >= secs - 1 and len(d_mic) >= len(vf) - 1,
          f"{len(vf)} flashes")
    check(f"clipe {n}: 'Tudo junto' tem todos os sons", len(mixc) >= (4 if n == 2 else 2) * (len(vf) - 1), f"{len(mixc)} cliques")
    if n == 2:
        check("clipe 2: jogo baixinho está em todo segundo", len(d_g) >= len(vf) - 1, f"{len(d_g)} cliques")
        gi, oi = names.index("Jogo"), names.index("Outros sons")
        pk = lambda i: float(np.abs(np.frombuffer(subprocess.run(
            [str(paths.FFMPEG), "-v", "error", "-i", str(out), "-map", f"0:a:{i}", "-ac", "1", "-f", "s16le", "-"],
            capture_output=True).stdout, np.int16)).max()) / 32768
        ratio = pk(gi) / max(pk(oi), 1e-9)
        check("clipe 2: jogo continua mais baixo que os outros sons (equilíbrio do PC mantido, ~1/25)",
              0.02 < ratio < 0.1, f"jogo/outros = {ratio:.3f}")
        check("clipe 2: Discord na faixa própria, em todo segundo", len(d_d) >= len(vf) - 1, f"{len(d_d)} cliques")
        check("clipe 2: jogo e Discord NÃO vazam em 'Outros sons'", len(pcc) <= len(vf) + 1, f"{len(pcc)} cliques")
        check("clipe 2: nada vaza na faixa 'Discord' nem na 'Jogo'", len(dcc) <= len(vf) + 1 and len(gcc) <= len(vf) + 1,
              f"Discord {len(dcc)}, Jogo {len(gcc)} cliques")
    worst = max([abs(x) for x in d_pc + d_mic + d_g + d_d] or [9])
    check(f"clipe {n}: som e imagem juntos (até 20 ms)", worst <= 0.020, f"pior {worst * 1000:.0f} ms")
    allv = d_pc + d_mic + d_g + d_d
    spread = max(allv) - min(allv) if d_pc else 9
    check(f"clipe {n}: atraso constante (não escorrega)", spread <= 0.005, f"variação {spread * 1000:.1f} ms")
    results.append(worst)

# ---- a gravação cai no meio (como quando o jogo entra em tela cheia) e volta: o clipe não pode perder o antes
time.sleep(3)
ring.proc.kill()                                   # simula o Windows derrubando a captura
ring.proc.wait(5)
time.sleep(1.5)                                    # o vigia do módulo demora ~0,25-0,5 s; aqui, com folga
ring.start(fps=60, quality="media", keep_secs=20, keep_old=True)
time.sleep(5)
t_end = time.time()
segs = ring.take(t_end, 12)
runs = sorted({sg.run for sg in segs})
v0 = segs[0].t0
dur_v = min(t_end, segs[-1].t1) - v0
r = cmd(f"tracks {v0:.6f} {v0 + dur_v:.6f} 1.0 {TMP} 1")
parts = r.split()
audio = audio_list(parts)
out = TMP / "clip-queda.mp4"
dur = build_clip(segs, t_end, audio, out)
vf_all = video_flashes(out)
# onde cada gravação começa dentro do clipe. Se a nova começou no MEIO de uma piscada, o 1º quadro dela já é branco
# e o detector acha que a piscada "começou" ali (atrasada): essa não serve para medir som x imagem
starts = [sg.t0 - v0 for k, sg in enumerate(segs) if k == 0 or segs[k - 1].run != sg.run]
vf = [x for x in vf_all if not any(0 <= x - st < 0.05 for st in starts[1:])]
pcc = audio_clicks(out, [t for _, t in audio].index("Outros sons" if parts[5] == "1" else "Som do PC"))
d_pc = pair(vf, pcc)
print(f"  info  gravações começam em {[round(x, 3) for x in starts]} s; piscadas ignoradas (começo no meio): "
      f"{[round(x, 3) for x in vf_all if x not in vf]}")
dec = subprocess.run([str(paths.FFMPEG), "-v", "error", "-i", str(out), "-f", "null", "NUL"], capture_output=True, text=True)
# o "null" do FFmpeg reclama de horários repetidos ao arredondar vídeo de quadros com horário real (aparece em
# qualquer clipe, com ou sem queda); o que vale é o MP4 ter os horários sempre avançando e decodificar sem erro
dec_err = "\n".join(ln for ln in dec.stderr.splitlines()
                     if "non monotonically increasing dts to muxer" not in ln and "Last message repeated" not in ln)
pk = subprocess.run([str(paths.FFPROBE), "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=dts",
                     "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.split()
dts = [int(v) for v in pk if v.lstrip("-").isdigit()]
mono = all(b > a for a, b in zip(dts, dts[1:]))
print(f"  info  clipe com queda: rodadas {runs}, {dur:.2f} s, flashes em {[round(x, 1) for x in vf]}")
print(f"  info  atraso som-imagem (ms): {[round(x * 1000) for x in d_pc]}")
check("queda: o clipe junta o antes e o depois da queda", len(runs) == 2, runs)
check("queda: duração ≈ pedida (12 s)", 11.9 <= dur <= 13.1, f"{dur:.2f}")
check("queda: tem imagem antes e depois do buraco", vf and vf[0] < 4 and vf[-1] > dur - 3, vf)
check("queda: som continua junto da imagem (até 20 ms)", d_pc and max(abs(x) for x in d_pc) <= 0.020 and len(d_pc) == len(vf),
      f"pior {max(abs(x) for x in d_pc) * 1000 if d_pc else 0:.0f} ms")
check("queda: o MP4 abre sem erro e os quadros só avançam no tempo", dec.returncode == 0 and not dec_err.strip()
      and mono and len(dts) > 100, f"{len(dts)} quadros {dec_err.strip()[-200:]}")

from katana.modules.clips.recorder import GRACE  # noqa: E402
# a rodada antiga só sai de vez depois de ~keep + GRACE pedaços novos (1 por segundo): espera isso, com folga
end = time.monotonic() + ring.keep + GRACE + 15
while time.monotonic() < end and any(sg.run == runs[0] for sg in list(ring.segs) + list(ring.retired)):
    time.sleep(0.5)
time.sleep(2)
check("rodada antiga apagada quando sai da lista", not (TMP / "buf" / f"r{runs[0]}").exists() or
      any(sg.run == runs[0] for sg in ring.segs), [d.name for d in (TMP / "buf").iterdir()])
check("só guarda os últimos ~20 s (pedaços antigos saem da lista)", len(ring.segs) <= ring.keep,
      f"{len(ring.segs)} pedaços, {ring.buffered:.1f} s contando o buraco da queda")
n_files = len(list((TMP / "buf").rglob("*.ts")))
check("pasta temporária não cresce sem parar", n_files <= 20 + 3 + GRACE + 1, f"{n_files} arquivos")
ring.stop()
p.stdin.write("quit\n")
p.stdin.flush()
p.wait(5)
check("desligar apaga os pedaços", not (TMP / "buf").exists())
print("\nRESULTADO:", "OK" if ok else "FALHOU", f"(arquivos de teste em {TMP})")
sys.exit(0 if ok else 1)
