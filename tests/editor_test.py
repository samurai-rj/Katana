"""Teste do editor de clipes com clipes SINTÉTICOS numa pasta temporária (nada da sua tela ou do seu som).

Cada faixa de teste é um tom diferente (Tudo junto 300 Hz, Jogo 500 Hz, Outros sons 700 Hz, Microfone 900 Hz),
então dá para conferir pelo som quais faixas ficaram no clipe editado.
Rode com:  .venv\\Scripts\\python.exe tests\\editor_test.py
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

TMP = Path(tempfile.mkdtemp(prefix="katana-edit-"))
os.environ.update(KATANA_CLIPS=str(TMP / "clipes"), KATANA_THUMBS=str(TMP / "thumbs"), KATANA_CLIPBUF=str(TMP / "buf"))
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from katana.core import paths  # noqa: E402
from katana.modules.clips import editor, library  # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


def make_clip(path: Path, secs: float, tracks: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-y",
           "-f", "lavfi", "-i", f"testsrc2=size=640x360:rate=30:duration={secs}"]
    for i, _ in enumerate(tracks):
        cmd += ["-f", "lavfi", "-i", f"sine=frequency={300 + 200 * i}:duration={secs}"]
    cmd += ["-map", "0:v"] + [x for i in range(len(tracks)) for x in ("-map", f"{i + 1}:a")]
    cmd += ["-c:v", "h264_nvenc", "-g", "30", "-c:a", "aac", "-b:a", "96k"]
    for i, t in enumerate(tracks):
        cmd += [f"-metadata:s:a:{i}", f"title={t}", f"-metadata:s:a:{i}", f"handler_name={t}"]
    subprocess.run(cmd + [str(path)], check=True, capture_output=True)


def freqs(mp4: Path, idx: int) -> set[int]:
    """Quais dos tons de teste (300/500/700/900 Hz) estão na faixa."""
    r = subprocess.run([str(paths.FFMPEG), "-loglevel", "error", "-i", str(mp4), "-map", f"0:a:{idx}", "-ac", "1",
                        "-ar", "8000", "-f", "s16le", "-"], capture_output=True)
    a = np.frombuffer(r.stdout, np.int16).astype(np.float32)
    if len(a) < 4000:
        return set()
    sp = np.abs(np.fft.rfft(a[:8000] if len(a) >= 8000 else a))
    hz = np.fft.rfftfreq(len(a[:8000]), 1 / 8000)
    ref = sp.max()
    return {f for f in (300, 500, 700, 900) if sp[np.argmin(abs(hz - f))] > ref * 0.2}


def probe(mp4: Path) -> dict:
    return library._probe(mp4)


def frames(mp4: Path) -> int:
    r = subprocess.run([str(paths.FFMPEG), "-hide_banner", "-i", str(mp4), "-map", "0:v", "-f", "null", "NUL"],
                       capture_output=True, text=True)
    import re
    m = re.findall(r"frame=\s*(\d+)", r.stderr)
    return int(m[-1]) if m else 0


NEW = paths.CLIPS / "Novo.mp4"
OLD = paths.CLIPS / "Antigo.mp4"
make_clip(NEW, 6, ["Tudo junto", "Jogo", "Outros sons", "Microfone"])
make_clip(OLD, 4, ["Som do PC", "Microfone"])
sha = hashlib.sha1(NEW.read_bytes()).hexdigest()

inf = editor.info("Novo.mp4")
check("editor mostra só as faixas separadas (sem 'Tudo junto')",
      [t["name"] for t in inf["tracks"]] == ["Jogo", "Outros sons", "Microfone"] and inf["has_mix"], inf["tracks"])
check("faixas antigas também aparecem", [t["name"] for t in editor.info("Antigo.mp4")["tracks"]] == ["Som do PC", "Microfone"])

strip = editor.filmstrip("Novo.mp4")
check("linha do tempo (tira de miniaturas)", strip.startswith("data:image/jpeg;base64,") and len(strip) > 2000, f"{len(strip) // 1024} KB")

url = editor.preview_audio("Novo.mp4", [1, 3])
pf = editor.PREVIEW / url.rsplit("/", 1)[1]
check("prévia: endereço interno e arquivo pronto", url.startswith("https://clipes-previa.katana/") and pf.exists(), url)
check("prévia: só Jogo + Microfone (500 + 900 Hz)", freqs(pf, 0) == {500, 900}, freqs(pf, 0))
check("prévia sem faixa nenhuma = sem som", editor.preview_audio("Novo.mp4", []) == "")
check("prévia ignora faixa inválida ('Tudo junto' = 0, 9)", editor.preview_audio("Novo.mp4", [0, 9]) == "")

# corte: 1,5 s a 4,0 s, tirando "Outros sons"
out = editor.export("Novo.mp4", 1.5, 4.0, [1, 3])
o = paths.CLIPS / out
pr = probe(o)
check("nome do editado", out == "Novo (editado).mp4", out)
check("corte exato (2,5 s)", abs(pr["dur"] - 2.5) < 0.07, f"{pr['dur']:.3f} s")
check("quadros certos (2,5 s × 30)", abs(frames(o) - 75) <= 1, frames(o))
check("faixas do editado: Tudo junto, Jogo, Microfone", pr["tracks"] == ["Tudo junto", "Jogo", "Microfone"], pr["tracks"])
check("'Tudo junto' nova = Jogo + Microfone (sem Outros sons)", freqs(o, 0) == {500, 900}, freqs(o, 0))
check("Jogo continua só o jogo", freqs(o, 1) == {500}, freqs(o, 1))
check("original não mudou", hashlib.sha1(NEW.read_bytes()).hexdigest() == sha)
check("progresso chegou a 100%", editor.progress["pct"] == 100 and not editor.progress["busy"], editor.progress)

out2 = editor.export("Novo.mp4", 0, 99, [1, 3])
check("segundo editado ganha outro nome", out2 == "Novo (editado) (2).mp4", out2)
check("fim além do clipe = até o fim", abs(probe(paths.CLIPS / out2)["dur"] - 6) < 0.1, probe(paths.CLIPS / out2)["dur"])

out3 = editor.export("Antigo.mp4", 0.5, 3.5, [0, 1], "Minha jogada")
pr3 = probe(paths.CLIPS / out3)
check("clipe antigo ganha 'Tudo junto' + nome escolhido", out3 == "Minha jogada.mp4" and
      pr3["tracks"] == ["Tudo junto", "Som do PC", "Microfone"] and freqs(paths.CLIPS / out3, 0) == {300, 500}, (out3, pr3["tracks"]))

out4 = editor.export("Novo.mp4", 0, 2, [])
check("tudo desligado = vídeo sem som", probe(paths.CLIPS / out4)["tracks"] == [], probe(paths.CLIPS / out4)["tracks"])

for args, why in ((("Novo.mp4", 2, 2.2, [1]), "trecho curto demais"), (("..\\x.mp4", 0, 2, [1]), "caminho estranho")):
    try:
        editor.export(*args)
        check(f"recusa: {why}", False)
    except ValueError:
        check(f"recusa: {why}", True)
check("não sobrou arquivo temporário", not list(paths.CLIPS.glob("~*")))
check("biblioteca lista os editados", len(library.list_clips()) == 6, [c["name"] for c in library.list_clips()])

print("\nRESULTADO:", "OK" if ok else "FALHOU", f"(arquivos de teste em {TMP})")
sys.exit(0 if ok else 1)
