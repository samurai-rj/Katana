"""Editor simples dos clipes: cortar começo/fim e escolher quais faixas de som ficam. O original nunca muda:
o resultado é um clipe NOVO ("<nome> (editado).mp4").

Faixas: se o clipe tem "Tudo junto", ela é a mistura das outras; o editor mexe nas separadas (Jogo, Outros
sons, Microfone...) e refaz a "Tudo junto" só com as que ficaram ligadas. Clipes sem "Tudo junto" (os
primeiros, só com "Som do PC" e "Microfone") ganham uma no editado, para qualquer player tocar tudo.

O vídeo é recodificado no chip de vídeo da placa (corte exato no quadro, não no quadro-chave mais perto).
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import quote

from ...core import paths
from . import library
from .recorder import _enc_args, pick_encoder, tag

log = logging.getLogger("katana.clips")
NOWIN = 0x08000000
MIX = "Tudo junto"
PREVIEW = library.THUMBS.parent / "preview"

progress = {"busy": False, "pct": 0.0, "name": "", "error": "", "out": ""}
_plock = threading.Lock()


def separate_tracks(meta: dict) -> list[tuple[int, str]]:
    """(índice da faixa no arquivo, nome) das faixas que dá para ligar/desligar."""
    return [(i, t) for i, t in enumerate(meta.get("tracks", [])) if t != MIX]


def info(name: str) -> dict:
    """O que o editor precisa: duração, faixas separadas, endereço do vídeo e a tira de miniaturas."""
    p = library._clip(name)
    meta = library._meta(p)
    return {"name": p.name, "title": p.stem, "dur": meta.get("dur", 0), "url": "https://clipes.katana/" + quote(p.name),
            "fps": meta.get("fps", 0), "has_mix": MIX in meta.get("tracks", []),
            "tracks": [{"idx": i, "name": t} for i, t in separate_tracks(meta)]}


def filmstrip(name: str) -> str:
    """10 quadros lado a lado (para a linha do tempo), guardado junto das miniaturas."""
    import base64
    p = library._clip(name)
    library.THUMBS.mkdir(parents=True, exist_ok=True)
    out = library.THUMBS / f"{library._key(p)}.strip.jpg"
    if not out.exists():
        dur = max(library._meta(p).get("dur", 1), 0.5)
        part = out.with_name(out.stem + ".part.jpg")
        subprocess.run([str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-y", "-i", str(p),
                        "-vf", f"fps=10/{dur:.3f},scale=160:-2,tile=10x1", "-frames:v", "1", "-q:v", "5", str(part)],
                       capture_output=True, timeout=60, creationflags=NOWIN)
        if not part.exists():
            raise RuntimeError("não deu para fazer a linha do tempo")
        os.replace(part, out)
    return "data:image/jpeg;base64," + base64.b64encode(out.read_bytes()).decode()


def preview_audio(name: str, tracks: list[int]) -> str:
    """Som de prévia (só as faixas ligadas, misturadas) para tocar junto do vídeo mudo no editor."""
    p = library._clip(name)
    meta = library._meta(p)
    valid = {i for i, _ in separate_tracks(meta)}
    tracks = sorted(int(t) for t in tracks if int(t) in valid)
    if not tracks:
        return ""
    PREVIEW.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(f"{library._key(p)}|{tracks}".encode()).hexdigest()[:16]
    out = PREVIEW / f"{key}.m4a"
    if not out.exists():
        ins = "".join(f"[0:a:{t}]" for t in tracks)
        flt = (f"{ins}amix=inputs={len(tracks)}:normalize=0:dropout_transition=0,alimiter=limit=0.97:level=false[a]"
               if len(tracks) > 1 else f"{ins}alimiter=limit=0.97:level=false[a]")
        cmd = [str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-y", "-i", str(p),
               "-filter_complex", flt, "-map", "[a]", "-c:a", "aac", "-b:a", "128k", "-f", "mp4", str(out) + ".part"]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120, creationflags=NOWIN)
        if r.returncode:
            raise RuntimeError("prévia do som: " + (r.stderr.strip().splitlines() or ["falhou"])[-1])
        os.replace(str(out) + ".part", out)
    _trim_preview_cache()
    return "https://clipes-previa.katana/" + out.name


def _trim_preview_cache(keep: int = 12) -> None:
    files = sorted(PREVIEW.glob("*.m4a"), key=lambda f: f.stat().st_mtime, reverse=True)
    for f in files[keep:]:
        try:
            f.unlink()
        except OSError:
            pass


def _unique(base: str) -> Path:
    out = paths.CLIPS / f"{base}.mp4"
    k = 2
    while out.exists():
        out = paths.CLIPS / f"{base} ({k}).mp4"
        k += 1
    return out


def export(name: str, start: float, end: float, tracks: list[int], new_title: str = "") -> str:
    """Gera o clipe editado. Devolve o nome do arquivo novo. Um de cada vez."""
    p = library._clip(name)
    meta = library._meta(p)
    dur = float(meta.get("dur", 0))
    start = max(0.0, float(start))
    end = min(dur, float(end)) if dur else float(end)
    if end - start < 0.5:
        raise ValueError("O trecho precisa ter pelo menos meio segundo")
    seps = separate_tracks(meta)
    valid = {i for i, _ in seps}
    keep = [(i, n) for i, n in seps if i in {int(t) for t in tracks} & valid]
    enc = pick_encoder()
    if not enc:
        raise RuntimeError("Nenhum codificador de vídeo funcionou nesta placa")
    title = library._BAD.sub("", new_title or "").strip().rstrip(".") or f"{p.stem} (editado)"
    out = _unique(title[:120])
    part = out.with_name("~" + out.stem + ".tmp")

    with _plock:
        if progress["busy"]:
            raise RuntimeError("Já tem um clipe sendo exportado; espere terminar")
        progress.update(busy=True, pct=0.0, name=out.name, error="", out="")
    try:
        cmd = [str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-y", "-nostats", "-progress", "pipe:1",
               "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(p)]
        maps = ["-map", "0:v:0"]
        meta_args: list[str] = []
        if keep:
            ins = "".join(f"[0:a:{i}]" for i, _ in keep)
            flt = (f"{ins}amix=inputs={len(keep)}:normalize=0:dropout_transition=0,alimiter=limit=0.97:level=false[mix]"
                   if len(keep) > 1 else f"{ins}alimiter=limit=0.97:level=false[mix]")
            cmd += ["-filter_complex", flt]
            maps += ["-map", "[mix]"] + [x for i, _ in keep for x in ("-map", f"0:a:{i}")]
            names = [MIX] + [n for _, n in keep]
            for k, n in enumerate(names):
                meta_args += [f"-metadata:s:a:{k}", f"title={n}", f"-metadata:s:a:{k}", f"handler_name={n}",
                              f"-disposition:a:{k}", "default" if k == 0 else "0"]
        fps = int(meta.get("fps") or 60)
        cmd += maps + ["-pix_fmt", "yuv420p", *_enc_args(enc, "alta", fps)]
        if keep:
            cmd += ["-c:a", "aac", "-b:a", "192k", *meta_args]
        etag = {"kind": "edit", "from": p.name}
        if meta.get("game"):
            etag["game"] = meta["game"]
        cmd += [*tag(etag), "-movflags", "+faststart", "-f", "mp4", str(part)]
        t0 = time.perf_counter()
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                errors="replace", creationflags=NOWIN)
        total = end - start
        for line in proc.stdout:
            m = re.match(r"out_time_us=(\d+)", line.strip())
            if m and total > 0:
                progress["pct"] = min(99.0, int(m[1]) / 1e6 / total * 100)
        err = proc.stderr.read()
        if proc.wait() != 0:
            part.unlink(missing_ok=True)
            raise RuntimeError("FFmpeg: " + (err.strip().splitlines() or ["falhou"])[-1])
        os.replace(part, out)
        log.info("clipe editado: %s (%.1f s de %s, faixas %s) em %.1f s", out.name, total, p.name,
                 [n for _, n in keep] or "sem som", time.perf_counter() - t0)
        progress.update(pct=100.0, out=out.name)
        return out.name
    except Exception as e:
        progress["error"] = str(e)
        raise
    finally:
        progress["busy"] = False
