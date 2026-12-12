"""Teste da biblioteca de clipes com clipes SINTÉTICOS (imagem e som de teste), numa pasta temporária.

Rode com:  .venv\\Scripts\\python.exe tests\\library_test.py
Obs.: o teste de apagar manda 1 clipe de teste (~100 KB, "Clipe de teste B") para a Lixeira de verdade.
"""
from __future__ import annotations

import base64
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="katana-lib-"))
os.environ.update(KATANA_CLIPS=str(TMP / "clipes"), KATANA_THUMBS=str(TMP / "thumbs"), KATANA_CLIPBUF=str(TMP / "buf"))
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from katana.core import paths  # noqa: E402
from katana.modules.clips import library as L  # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


def make_clip(path: Path, secs: float, tracks: list[str]) -> None:
    """Clipe de mentira igual aos do Katana: vídeo H.264 + faixas AAC com nome."""
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-y",
           "-f", "lavfi", "-i", f"testsrc2=size=640x360:rate=30:duration={secs}"]
    for i, _ in enumerate(tracks):
        cmd += ["-f", "lavfi", "-i", f"sine=frequency={300 + 200 * i}:duration={secs}"]
    cmd += ["-map", "0:v"]
    for i in range(len(tracks)):
        cmd += ["-map", f"{i + 1}:a"]
    cmd += ["-c:v", "libx264" if False else "h264_mf", "-c:a", "aac", "-b:a", "64k"]
    for i, t in enumerate(tracks):
        cmd += [f"-metadata:s:a:{i}", f"title={t}", f"-metadata:s:a:{i}", f"handler_name={t}"]
    cmd += [str(path)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:                      # sem h264_mf: usa o codificador da placa como os clipes de verdade
        cmd[cmd.index("h264_mf")] = "h264_nvenc"
        subprocess.run(cmd, check=True, capture_output=True)


A = paths.CLIPS / "Clipe de teste A.mp4"
B = paths.CLIPS / "Clipe de teste B.mp4"
C = paths.CLIPS / "Clipe de teste C.mp4"
make_clip(A, 3, ["Tudo junto", "Som do PC", "Microfone"])
time.sleep(1.1)
make_clip(B, 2, ["Tudo junto", "Jogo", "Outros sons", "Microfone"])
time.sleep(1.1)
make_clip(C, 4, ["Tudo junto", "Jogo", "Outros sons", "Microfone"])
(paths.CLIPS / "~Clipe em andamento.tmp").write_bytes(b"x")
(paths.CLIPS / "nota.txt").write_text("não é clipe")

lst = L.list_clips()
check("lista só os MP4 (sem .tmp e sem outros arquivos)", [c["name"] for c in lst] ==
      ["Clipe de teste C.mp4", "Clipe de teste B.mp4", "Clipe de teste A.mp4"], [c["name"] for c in lst])
c = {x["name"]: x for x in lst}
check("lê duração", abs(c["Clipe de teste C.mp4"]["dur"] - 4) < 0.2 and abs(c["Clipe de teste A.mp4"]["dur"] - 3) < 0.2,
      [round(x["dur"], 2) for x in lst])
check("lê resolução e fps", (c["Clipe de teste A.mp4"]["h"], c["Clipe de teste A.mp4"]["fps"]) == (360, 30))
check("lê os nomes das faixas", c["Clipe de teste B.mp4"]["tracks"] == ["Tudo junto", "Jogo", "Outros sons", "Microfone"]
      and c["Clipe de teste A.mp4"]["tracks"] == ["Tudo junto", "Som do PC", "Microfone"], c["Clipe de teste B.mp4"]["tracks"])
check("endereço para o player", c["Clipe de teste A.mp4"]["url"].startswith("https://clipes.katana/") and "%20" in c["Clipe de teste A.mp4"]["url"])

t0 = time.perf_counter()
u = L.thumb("Clipe de teste A.mp4")
t1 = time.perf_counter()
u2 = L.thumb("Clipe de teste A.mp4")
t2 = time.perf_counter()
jpg = base64.b64decode(u.split(",", 1)[1])
check("miniatura é um JPEG", u.startswith("data:image/jpeg;base64,") and jpg[:2] == b"\xff\xd8", f"{len(jpg) // 1024} KB")
check("miniatura fica guardada (2ª vez sem FFmpeg)", u2 == u and (t2 - t1) < 0.05, f"1ª {t1 - t0:.2f} s, 2ª {t2 - t1:.3f} s")

for bad in ("..\\fora.mp4", "C:\\Windows\\win.ini", "nota.txt", "~Clipe em andamento.tmp", "nao existe.mp4", "a/b.mp4"):
    try:
        L.thumb(bad)
        check(f"recusa {bad!r}", False)
    except ValueError:
        check(f"recusa {bad!r}", True)

new = L.rename("Clipe de teste A.mp4", 'Jogada: incrível? <1>')
check("renomeia (tirando caracteres proibidos)", new == "Jogada incrível 1.mp4" and (paths.CLIPS / new).exists(), new)
try:
    L.rename(new, "Clipe de teste C")
    check("não deixa renomear para um nome que já existe", False)
except ValueError:
    check("não deixa renomear para um nome que já existe", True)
try:
    L.rename(new, "   ")
    check("não deixa nome vazio", False)
except ValueError:
    check("não deixa nome vazio", True)

L.thumb("Clipe de teste B.mp4")
n_before = len(list(L.THUMBS.glob("*.jpg")))
L.delete("Clipe de teste B.mp4")
check("apagar tira o arquivo da pasta (vai para a Lixeira)", not B.exists())
check("apagar limpa a miniatura dele", len(list(L.THUMBS.glob("*.jpg"))) < n_before, f"{n_before} -> {len(list(L.THUMBS.glob('*.jpg')))}")
check("lista atualizada", [x["name"] for x in L.list_clips()] == ["Clipe de teste C.mp4", "Jogada incrível 1.mp4"])
r0 = L.rev()
time.sleep(0.05)
L.rename("Clipe de teste C.mp4", "Outro nome")
check("pasta mudou -> 'rev' muda (a janela recarrega)", L.rev() != r0)

print("\nRESULTADO:", "OK" if ok else "FALHOU", f"(arquivos de teste em {TMP})")
sys.exit(0 if ok else 1)
