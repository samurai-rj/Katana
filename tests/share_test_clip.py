"""Clipe de TESTE (imagem com ruído e bipes) na pasta de clipes configurada: usado por share_test e links_test."""
from __future__ import annotations

import subprocess

from katana.core import paths
from katana.modules.clips.recorder import pick_encoder


def make_clip(name: str, secs: int, size: str = "1920x1080", fps: int = 60) -> str:
    paths.CLIPS.mkdir(parents=True, exist_ok=True)
    out = paths.CLIPS / name
    tones = [440, 660, 880]
    cmd = [str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-y",
           "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={fps},noise=alls=40:allf=t",
           *[x for t in tones for x in ("-f", "lavfi", "-i", f"sine=frequency={t}:sample_rate=48000")],
           "-t", str(secs), "-map", "0:v", "-map", "1:a", "-map", "2:a", "-map", "3:a",
           "-c:v", pick_encoder() or "h264_mf", "-b:v", "40M", "-c:a", "aac", "-b:a", "160k"]
    for k, n in enumerate(("Tudo junto", "Jogo", "Microfone")):
        cmd += [f"-metadata:s:a:{k}", f"title={n}", f"-metadata:s:a:{k}", f"handler_name={n}"]
    subprocess.run(cmd + [str(out)], check=True, timeout=600, creationflags=0x08000000)
    return name
