"""Teste da gravação longa, sem a sua tela e sem o seu som (imagem e som de teste, como o clips_sync).

Grava ~45 s com a gravação contínua guardando só 20 s: os pedaços de vídeo da gravação longa têm que ficar,
o som vem em pedaços de 10 s pelo worker e, no fim, sai um MP4 com as faixas certas, o som junto da imagem do
começo ao fim, a etiqueta "gravação" e nada sobrando na pasta temporária.
Rode com:  .venv\\Scripts\\python.exe tests\\longrec_test.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="katana-longrec-"))
os.environ.update(KATANA_CLIPS_FAKE="1", KATANA_REPLAY_FAKE="sync", KATANA_CLIPBUF=str(TMP / "buf"),
                  KATANA_CLIPS=str(TMP / "clips"), KATANA_DATA=str(TMP / "data"))
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from katana.core import notify, paths  # noqa: E402
from katana.modules.clips import library  # noqa: E402
from katana.modules.clips import longrec as LR  # noqa: E402
from katana.modules.clips.recorder import VideoRing  # noqa: E402

notify.show = lambda *a, **k: None               # sem balões na bandeja durante o teste
ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


# as medições de flash/clique do teste de sincronia (sem rodar o teste de lá)
src = (ROOT / "tests" / "clips_sync.py").read_text(encoding="utf-8")
ns: dict = {"np": __import__("numpy"), "subprocess": subprocess, "re": __import__("re"), "paths": paths, "Path": Path}
for fn in ("def video_flashes", "def audio_clicks", "def pair"):
    a = src.index(fn)
    b = src.index("\n\n\n", a)
    exec(src[a:b], ns)
video_flashes, audio_clicks, pair = ns["video_flashes"], ns["audio_clicks"], ns["pair"]


class Audio:
    """O worker de som de verdade (com som de teste), falando pelo mesmo protocolo do audiohub."""
    def __init__(self):
        self.p = subprocess.Popen([sys.executable, "-m", "katana", "--worker", "replay"], cwd=str(ROOT), env=os.environ,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self.game = ""

    def cmd(self, t, timeout=20):
        self.p.stdin.write(t + "\n")
        self.p.stdin.flush()
        while True:
            line = self.p.stdout.readline().strip()
            if not line.startswith(("lv", "game ", "log ", "discord ")):
                return line


class Mod:
    """O que a gravação longa usa do módulo Clipes."""
    running = True
    last_file = save_error = ""
    last_at = 0.0

    def __init__(self):
        self.video = VideoRing()
        self.audio = Audio()
        self.joins = []

    def _get(self, k, d):
        return {"beep": False, "with_mic": True, "auto_volume": True}.get(k, d)

    def _join(self):
        self.joins.append(45 if self.rec.active else 20)
        self.audio.cmd(f"keep {self.joins[-1]}")

    def notify_changed(self):
        pass


m = Mod()
m.rec = LR.LongRec(m)
m.audio.cmd("mic padrão")
m.audio.cmd("keep 20")
m.audio.cmd("games 1")
m.video.start(fps=60, quality="media", keep_secs=20)
time.sleep(4)
check("gravação contínua rodando (guarda 20 s)", m.video.alive and m.video.segs, f"{len(m.video.segs)} pedaços")

m.rec.start()
check("gravação longa começou e o som passou a guardar mais (folga)", m.rec.active and m.joins[-1] == 45, m.joins)
time.sleep(45)
n_held = len(m.video.hold or [])
check("pedaços de vídeo da gravação ficam mesmo depois de sair da memória normal", n_held >= 44, f"{n_held} guardados")
m.rec.stop()
t0 = time.time()
while m.rec.saving and time.time() - t0 < 120:
    time.sleep(0.2)
took = time.time() - t0
check("salvou", not m.rec.saving and not m.rec.error and m.last_file, m.rec.error or m.last_file)
out = Path(m.last_file)
print(f"  info  {out.name}: {out.stat().st_size / 1e6:.1f} MB, salvou em {took:.1f} s, {m.rec.k} pedaços de som, "
      f"perdidos {m.rec.missed}")
check("nome 'Gravação <data>'", out.name.startswith("Gravação ") and out.suffix == ".mp4", out.name)
probe = json.loads(subprocess.run([str(paths.FFPROBE), "-v", "error", "-show_streams", "-show_format", "-of", "json",
                                   str(out)], capture_output=True, text=True).stdout)
names = [s.get("tags", {}).get("handler_name", "") for s in probe["streams"] if s["codec_type"] == "audio"]
dur = float(probe["format"]["duration"])
check("faixas: Tudo junto, Jogo, Discord, Outros sons, Microfone",
      names == ["Tudo junto", "Jogo", "Discord", "Outros sons", "Microfone"], names)
check("duração ≈ o tempo gravado (45 s)", 44 <= dur <= 47.5, f"{dur:.2f} s")
meta = library._probe(out)
check("biblioteca reconhece como gravação", meta["kind"] == "rec", meta.get("kind"))

vf = video_flashes(out)
pcc = audio_clicks(out, names.index("Outros sons"))
mcc = audio_clicks(out, names.index("Microfone"))
gcc = audio_clicks(out, names.index("Jogo"), 0.005)
dcc = audio_clicks(out, names.index("Discord"))
mixc = audio_clicks(out, 0, 0.005)
d_pc, d_mic, d_g, d_d = pair(vf, pcc), pair(vf, mcc, 0.5), pair(vf, gcc, 0.25), pair(vf, dcc, 0.75)
allv = d_pc + d_mic + d_g + d_d
print(f"  info  flashes {len(vf)} · cliques PC {len(pcc)} mic {len(mcc)} jogo {len(gcc)} discord {len(dcc)} tudo {len(mixc)}")
print(f"  info  atraso (ms) primeiros/últimos: {[round(x * 1000) for x in d_pc[:3]]} … {[round(x * 1000) for x in d_pc[-3:]]}")
# O SOM é a parte nova (pedaços de 10 s emendados): os cliques de cada faixa têm que vir exatamente a cada 1 s
# do começo ao fim, sem buraco nem repetição nas emendas
import numpy as np  # noqa: E402
for nm, cc, sh in (("Outros sons", pcc, 0.0), ("Microfone", mcc, 0.5), ("Jogo", gcc, 0.25), ("Discord", dcc, 0.75)):
    gaps = np.diff(cc)
    want = int((dur - (cc[0] if cc else 0)) // 1) + 1 if cc else 0
    check(f"{nm}: um clique a cada 1,000 s do começo ao fim (emendas sem buraco)",
          len(cc) >= want - 1 and len(gaps) and float(np.max(np.abs(gaps - 1.0))) <= 0.002,
          f"{len(cc)} cliques, desvio máx {float(np.max(np.abs(gaps - 1.0))) * 1000 if len(gaps) else 0:.1f} ms")
# a IMAGEM de teste varia 1 quadro (16,7 ms) para lá e para cá com o PC ocupado (igual no clips_sync): por isso
# a mediana tem que ser pequena e nenhum flash pode passar de 1 quadro + 10 ms
import statistics  # noqa: E402
med = statistics.median(allv) if allv else 9
check("som junto da imagem (mediana até 20 ms; nenhum além de 1 quadro + 10 ms)",
      abs(med) <= 0.020 and max(abs(x) for x in allv) <= 0.027 and len(d_pc) >= len(vf) - 1,
      f"mediana {med * 1000:.0f} ms, pior {max(abs(x) for x in allv) * 1000:.0f} ms, {len(vf)} flashes")
check("'Tudo junto' tem todos os sons", len(mixc) >= 4 * (len(vf) - 1), f"{len(mixc)} cliques")
check("nada vaza em 'Outros sons'", len(pcc) <= len(vf) + 1, f"{len(pcc)} cliques")

time.sleep(2)
segs_now = len(list(paths.CLIPBUF.rglob("*.ts")))
from katana.modules.clips.recorder import GRACE  # noqa: E402
check("depois de salvar, a pasta temporária volta ao tamanho normal", segs_now <= 20 + 3 + GRACE + 2,
      f"{segs_now} pedaços no disco (normal: até {20 + 3 + GRACE + 2})")
check("pedaços de som apagados", not m.rec.folder.exists())
check("som voltou a guardar só o tempo do clipe", m.joins[-1] == 20, m.joins)

# segunda gravação curtinha: começa e termina de novo sem sobra da primeira
m.rec.start()
time.sleep(6)
m.rec.finish_now()
out2 = Path(m.last_file)
d2 = float(json.loads(subprocess.run([str(paths.FFPROBE), "-v", "error", "-show_format", "-of", "json", str(out2)],
                                     capture_output=True, text=True).stdout)["format"]["duration"])
check("segunda gravação (6 s) sai certa e separada", out2 != out and 5 <= d2 <= 8.5, f"{out2.name} {d2:.2f} s")

m.video.stop()
m.audio.cmd("quit")
m.audio.p.wait(5)
print("\nRESULTADO:", "OK" if ok else "FALHOU", f"(arquivos de teste em {TMP})")
sys.exit(0 if ok else 1)
