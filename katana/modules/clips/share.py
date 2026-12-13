"""Cópia leve de um clipe para mandar no Discord/WhatsApp: até ~19 MB (o Discord grátis aceita 20 MB), H.264
com uma faixa de som ("Tudo junto"), que qualquer app toca. O original nunca muda.

A cópia fica em %LOCALAPPDATA%\\Katana\\share (só as últimas, é um cache) e vai para a área de transferência
como ARQUIVO: no Discord é só Ctrl+V. Nada é enviado para a internet aqui.
"""
from __future__ import annotations

import ctypes
import logging
import os
import re
import shutil
import struct
import subprocess
import threading
import time
from pathlib import Path

from ...core import paths
from . import library
from .recorder import pick_encoder

log = logging.getLogger("katana.clips")
NOWIN = 0x08000000
MIX = "Tudo junto"
SHARE = Path(os.environ.get("KATANA_SHARE") or paths.CLIPBUF.parent / "share")
LIMIT = 19_500_000          # bytes; o Discord grátis aceita 20 MB
TARGET = 18_500_000         # o que miramos (o codificador da placa erra um pouco para cima ou para baixo)
MIN_VKBPS = 450             # abaixo disso a imagem fica ruim demais: melhor cortar o clipe

progress = {"busy": False, "pct": 0.0, "name": "", "error": ""}
_plock = threading.Lock()


def plan(dur: float, src_h: int, src_fps: int, has_audio: bool, target: int = TARGET) -> dict:
    """Altura, fps e bitrates que cabem em 'target' bytes. ValueError se o clipe for longo demais."""
    if dur <= 0:
        raise ValueError("Não deu para ler a duração do clipe")
    akbps = (128 if dur <= 120 else 96) if has_audio else 0
    vkbps = int(target * 8 / dur / 1000 * 0.97) - akbps          # 3% para o "envelope" do MP4
    if vkbps < MIN_VKBPS:
        max_s = int(target * 8 * 0.97 / 1000 / (MIN_VKBPS + akbps))
        raise ValueError(f"Clipe longo demais para caber em 20 MB com qualidade. Corte no ✂ Editar para até "
                         f"{max_s // 60} min {max_s % 60:02d} s" if max_s >= 60 else
                         f"Clipe longo demais para caber em 20 MB com qualidade. Corte no ✂ Editar para até {max_s} s")
    h = 1080 if vkbps >= 6000 else 720 if vkbps >= 1500 else 480
    h = min(h, src_h or h)
    h -= h % 2
    fps = min(src_fps or 60, 60)
    if vkbps < 2500 and fps > 30:
        fps = 30
    return {"h": h, "fps": fps, "vkbps": vkbps, "akbps": akbps}


def _venc(enc: str, vkbps: int, fps: int) -> list[str]:
    b, mx, buf = f"{vkbps}k", f"{int(vkbps * 1.5)}k", f"{vkbps * 2}k"
    gop = ["-g", str(fps * 2), "-bf", "0"]
    if enc == "h264_nvenc":
        return ["-c:v", enc, "-preset", "p5", "-tune", "hq", "-multipass", "qres", "-rc", "vbr",
                "-b:v", b, "-maxrate", mx, "-bufsize", buf, *gop]
    if enc == "h264_amf":
        return ["-c:v", enc, "-quality", "quality", "-rc", "vbr_peak", "-b:v", b, "-maxrate", mx, "-bufsize", buf, *gop]
    if enc == "h264_qsv":
        return ["-c:v", enc, "-preset", "slower", "-b:v", b, "-maxrate", mx, "-bufsize", buf, *gop]
    return ["-c:v", enc, "-rate_control", "cbr", "-b:v", b, *gop]


def _safe_name(title: str) -> str:
    return library._BAD.sub("", title).strip().rstrip(".")[:100] or "clipe"


def _trim_cache(keep: int = 8) -> None:
    dirs = sorted((d for d in SHARE.glob("*") if d.is_dir()), key=lambda d: d.stat().st_mtime, reverse=True)
    for d in dirs[keep:]:
        shutil.rmtree(d, ignore_errors=True)


def light_copy(name: str) -> dict:
    """Faz (ou reaproveita) a cópia leve. Devolve {path, size, h, fps, cached}."""
    p = library._clip(name)
    meta = library._meta(p)
    tracks = meta.get("tracks", [])
    a_idx = tracks.index(MIX) if MIX in tracks else (0 if tracks else None)
    pl = plan(float(meta.get("dur", 0)), int(meta.get("h") or 0), int(meta.get("fps") or 0), a_idx is not None)
    folder = SHARE / library._key(p)
    out = folder / f"{_safe_name(p.stem)}.mp4"
    if out.exists() and 0 < out.stat().st_size <= LIMIT:
        os.utime(folder)
        return {"path": str(out), "size": out.stat().st_size, "h": pl["h"], "fps": pl["fps"], "cached": True}
    enc = pick_encoder()
    if not enc:
        raise RuntimeError("Nenhum codificador de vídeo funcionou nesta placa")

    with _plock:
        if progress["busy"]:
            raise RuntimeError("Já tem uma cópia sendo preparada; espere terminar")
        progress.update(busy=True, pct=0.0, name=p.name, error="")
    try:
        folder.mkdir(parents=True, exist_ok=True)
        part = folder / "~parte.mp4"
        dur = float(meta["dur"])
        vk = pl["vkbps"]
        t0 = time.perf_counter()
        for attempt in range(3):                       # passou do limite: tenta de novo com menos bitrate
            cmd = [str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-y", "-nostats", "-progress", "pipe:1",
                   "-i", str(p), "-map", "0:v:0"]
            if a_idx is not None:
                cmd += ["-map", f"0:a:{a_idx}"]
            cmd += ["-vf", f"scale=-2:{pl['h']}:flags=bicubic,fps={pl['fps']}", "-pix_fmt", "yuv420p",
                    *_venc(enc, vk, pl["fps"])]
            if a_idx is not None:
                cmd += ["-c:a", "aac", "-b:a", f"{pl['akbps']}k", "-ac", "2"]
            cmd += ["-map_metadata", "-1", "-movflags", "+faststart", "-f", "mp4", str(part)]
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                    errors="replace", creationflags=NOWIN)
            for line in proc.stdout:
                m = re.match(r"out_time_us=(\d+)", line.strip())
                if m:
                    progress["pct"] = min(99.0, (attempt * 100 + int(m[1]) / 1e6 / dur * 100) / (attempt + 1))
            err = proc.stderr.read()
            if proc.wait() != 0:
                part.unlink(missing_ok=True)
                raise RuntimeError("FFmpeg: " + (err.strip().splitlines() or ["falhou"])[-1])
            size = part.stat().st_size
            if size <= LIMIT:
                break
            log.info("cópia leve passou do limite (%.1f MB a %d kbps); tentando com menos", size / 1e6, vk)
            vk = int(vk * TARGET / size * 0.95)
        else:
            part.unlink(missing_ok=True)
            raise RuntimeError("Não coube em 20 MB. Corte o clipe no ✂ Editar e tente de novo")
        os.replace(part, out)
        _trim_cache()
        log.info("cópia leve: %s → %.1f MB, %dp%d, %d kbps, %.1f s", p.name, size / 1e6, pl["h"], pl["fps"], vk,
                 time.perf_counter() - t0)
        progress["pct"] = 100.0
        return {"path": str(out), "size": size, "h": pl["h"], "fps": pl["fps"], "cached": False}
    except Exception as e:
        progress["error"] = str(e)
        raise
    finally:
        progress["busy"] = False


# ---------------------------------------------------------------- área de transferência (arquivo, como no Explorer)
CF_HDROP = 15
GMEM_MOVEABLE = 0x0002
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_u32 = ctypes.WinDLL("user32", use_last_error=True)
_k32.GlobalAlloc.restype = ctypes.c_void_p
_k32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
_k32.GlobalLock.restype = ctypes.c_void_p
_k32.GlobalLock.argtypes = [ctypes.c_void_p]
_k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
_k32.GlobalFree.argtypes = [ctypes.c_void_p]
_u32.SetClipboardData.restype = ctypes.c_void_p
_u32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
_u32.RegisterClipboardFormatW.restype = ctypes.c_uint
_u32.RegisterClipboardFormatW.argtypes = [ctypes.c_wchar_p]


def _hglobal(data: bytes):
    h = _k32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not h:
        raise OSError("sem memória para a área de transferência")
    ptr = _k32.GlobalLock(h)
    ctypes.memmove(ptr, data, len(data))
    _k32.GlobalUnlock(h)
    return h


def dropfiles(path: str) -> bytes:
    """Estrutura DROPFILES (CF_HDROP) com um arquivo: pFiles, pt.x, pt.y, fNC, fWide + caminho UTF-16 + \\0\\0."""
    return struct.pack("<IiiII", 20, 0, 0, 0, 1) + (os.path.abspath(path) + "\0\0").encode("utf-16-le")


def copy_file(path: str) -> None:
    """Põe o arquivo na área de transferência do jeito do Explorer (Ctrl+V cola o arquivo no Discord)."""
    dropfiles_ = dropfiles(path)
    effect = struct.pack("<I", 1)                                        # DROPEFFECT_COPY
    for _ in range(10):                                                  # outro programa pode estar com ela aberta
        if _u32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise OSError("a área de transferência está ocupada por outro programa; tente de novo")
    try:
        _u32.EmptyClipboard()
        for fmt, data in ((CF_HDROP, dropfiles_), (_u32.RegisterClipboardFormatW("Preferred DropEffect"), effect)):
            h = _hglobal(data)
            if not _u32.SetClipboardData(fmt, h):
                _k32.GlobalFree(h)
                raise OSError("não deu para copiar")
    finally:
        _u32.CloseClipboard()


def for_discord(name: str) -> dict:
    r = light_copy(name)
    copy_file(r["path"])
    return r
