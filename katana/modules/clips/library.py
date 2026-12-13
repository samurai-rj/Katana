"""Biblioteca dos clipes: lista o que está na pasta Katana Clipes, faz miniaturas e cuida de apagar/renomear.

Funciona mesmo com o módulo Clipes desligado (é só a pasta). As miniaturas e as informações (duração,
faixas) ficam guardadas em %LOCALAPPDATA%\\Katana\\thumbs para não chamar o FFmpeg toda vez.
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import logging
import os
import re
import subprocess
import threading
from ctypes import wintypes
from pathlib import Path
from urllib.parse import quote

from ...core import paths

log = logging.getLogger("katana.clips")
NOWIN = 0x08000000                     # CREATE_NO_WINDOW
THUMBS = Path(os.environ.get("KATANA_THUMBS") or paths.CLIPBUF.parent / "thumbs")
_lock = threading.Lock()
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
META_V = 2                             # muda quando _probe passa a ler coisa nova (refaz o que estava guardado)


def _clip(name: str) -> Path:
    """Só arquivos .mp4 que estão direto na pasta dos clipes (nada de ../ ou outro caminho)."""
    if not isinstance(name, str) or not name.lower().endswith(".mp4") or _BAD.search(name) or name.startswith("~"):
        raise ValueError("clipe inválido")
    p = paths.CLIPS / name
    if not p.is_file():
        raise ValueError("Esse clipe não existe mais (foi apagado ou movido?)")
    return p


def _key(p: Path) -> str:
    st = p.stat()
    return hashlib.sha1(f"{p.name}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:16]


def _probe(p: Path) -> dict:
    """Duração, tamanho do vídeo e nomes das faixas de som, lendo o que o FFmpeg diz do arquivo."""
    r = subprocess.run([str(paths.FFMPEG), "-hide_banner", "-i", str(p)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=20, creationflags=NOWIN)
    err = r.stderr
    info: dict = {"dur": 0.0, "w": 0, "h": 0, "fps": 0, "tracks": [], "v": META_V, "game": "", "kind": ""}
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    if m:
        info["dur"] = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    cur = None
    for line in err.splitlines():
        s = line.strip()
        km = re.match(r"comment\s*:\s*katana:(\{.*\})\s*$", s)
        if km and not info["kind"]:                # etiqueta que o Katana grava (jogo e tipo)
            try:
                tagd = json.loads(km[1])
                info["game"] = str(tagd.get("game") or "")[:60]
                info["kind"] = str(tagd.get("kind") or "")[:10]
            except ValueError:
                pass
            continue
        vm = re.match(r"Stream #0:\d+.*?: Video: .*?, (\d{2,5})x(\d{2,5})", s)
        if vm:
            info["w"], info["h"] = int(vm[1]), int(vm[2])
            fm = re.search(r"([\d.]+) fps", s)
            info["fps"] = round(float(fm[1])) if fm else 0
            cur = None
        elif re.match(r"Stream #0:\d+.*?: Audio:", s):
            cur = {"name": f"Faixa {len(info['tracks']) + 1}"}
            info["tracks"].append(cur)
        elif s.startswith("Stream #"):
            cur = None
        elif cur is not None and re.match(r"(title|handler_name)\s*:", s):
            val = s.split(":", 1)[1].strip()
            if val and not val.lower().startswith(("soundhandler", "iso media")):
                cur["name"] = val
    info["tracks"] = [t["name"] for t in info["tracks"]]
    if not info["kind"]:                           # clipes de antes da etiqueta: pelo nome
        st = p.stem.lower()
        info["kind"] = "edit" if "(editado)" in st else "rec" if st.startswith("gravação") else "clip"
    return info


def _meta(p: Path) -> dict:
    THUMBS.mkdir(parents=True, exist_ok=True)
    k = _key(p)
    f = THUMBS / f"{k}.json"
    if f.exists():
        try:
            got = json.loads(f.read_text(encoding="utf-8"))
            if got.get("v") == META_V:
                return got
        except (OSError, ValueError):
            pass
    info = _probe(p)
    f.write_text(json.dumps(info), encoding="utf-8")
    return info


def list_clips() -> list[dict]:
    if not paths.CLIPS.exists():
        return []
    out = []
    files = sorted((p for p in paths.CLIPS.glob("*.mp4") if not p.name.startswith("~")),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    for p in files:
        try:
            st = p.stat()
            with _lock:
                meta = _meta(p)
            out.append({"name": p.name, "title": p.stem, "size": st.st_size, "mtime": st.st_mtime,
                        "url": "https://clipes.katana/" + quote(p.name), **meta})
        except Exception:                                   # arquivo sendo escrito, corrompido etc.
            log.debug("biblioteca: %s", p, exc_info=True)
    return out


def thumb(name: str) -> str:
    """Miniatura (JPEG 320 px) como data: URL, feita uma vez e guardada."""
    p = _clip(name)
    THUMBS.mkdir(parents=True, exist_ok=True)
    with _lock:
        jpg = THUMBS / f"{_key(p)}.jpg"
        if not jpg.exists():
            dur = _meta(p).get("dur") or 2
            t = min(max(dur * 0.4, 0), max(dur - 0.5, 0))
            part = jpg.with_suffix(".part.jpg")
            subprocess.run([str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.2f}",
                            "-i", str(p), "-frames:v", "1", "-vf", "scale=320:-2", "-q:v", "4", str(part)],
                           capture_output=True, timeout=20, creationflags=NOWIN)
            if not part.exists():
                raise RuntimeError("não deu para fazer a miniatura")
            os.replace(part, jpg)
        return "data:image/jpeg;base64," + base64.b64encode(jpg.read_bytes()).decode()


def clean_thumbs() -> None:
    """Apaga miniaturas de clipes que não existem mais."""
    if not THUMBS.exists():
        return
    alive = set()
    for p in paths.CLIPS.glob("*.mp4") if paths.CLIPS.exists() else []:
        try:
            alive.add(_key(p))
        except OSError:
            pass
    for f in THUMBS.iterdir():
        if f.stem.split(".")[0] not in alive:
            try:
                f.unlink()
            except OSError:
                pass


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


def to_recycle_bin(p: Path) -> None:
    """Manda para a Lixeira (dá para recuperar), sem janela de confirmação do Windows."""
    FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 3, 0x4, 0x10, 0x40, 0x400
    op = _SHFILEOPSTRUCTW(None, FO_DELETE, str(p) + "\0", None,
                          FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI, False, None, None)
    rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if rc or op.fAnyOperationsAborted or p.exists():
        raise RuntimeError(f"O Windows não deixou apagar (código {rc}). O clipe está aberto em outro programa?")


def delete(name: str) -> None:
    p = _clip(name)
    to_recycle_bin(p)
    log.info("clipe para a Lixeira: %s", name)
    clean_thumbs()


def rename(name: str, new_title: str) -> str:
    p = _clip(name)
    t = _BAD.sub("", str(new_title or "")).strip().rstrip(".")
    if not t:
        raise ValueError("Escreva um nome para o clipe")
    if len(t) > 120:
        raise ValueError("Nome muito comprido (máximo 120 letras)")
    dst = p.with_name(t + ".mp4")
    if dst.exists() and dst.resolve() != p.resolve():
        raise ValueError("Já existe um clipe com esse nome")
    p.rename(dst)
    log.info("clipe renomeado: %s -> %s", name, dst.name)
    return dst.name


def reveal(name: str) -> None:
    p = _clip(name)
    subprocess.Popen(["explorer", "/select,", str(p)], creationflags=NOWIN)


def open_external(name: str) -> None:
    os.startfile(_clip(name))


def rev() -> int:
    """Muda quando a pasta muda (clipe novo, apagado, renomeado): a janela recarrega a lista."""
    try:
        return paths.CLIPS.stat().st_mtime_ns
    except OSError:
        return 0
