"""Gravação contínua da tela para os Clipes.

O FFmpeg grava a tela (Desktop Duplication, `ddagrab`) com o chip de vídeo da placa e corta em pedaços de
1 s numa pasta temporária, reaproveitando sempre os mesmos nomes (só ficam os últimos minutos).
Cada quadro leva o horário do relógio do PC no instante da captura (`setpts=RTCTIME`), então sabemos o horário
exato de cada pedaço e dá para juntar com o som (que o worker de áudio guarda pelo mesmo relógio).

KATANA_CLIPS_FAKE=1: em vez da tela, uma imagem de teste que pisca branca no começo de cada segundo cheio
do relógio (o teste de sincronia confere se o clique do som cai junto do flash).
"""
from __future__ import annotations

import collections
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from ...core import paths

log = logging.getLogger("katana.clips")

SEG = 1.0                      # segundos por pedaço
FAKE = os.environ.get("KATANA_CLIPS_FAKE") == "1"
QUALITY = {"alta": (21, "40M"), "media": (25, "20M"), "leve": (29, "10M")}   # (cq, teto de bitrate)
NOWIN = subprocess.CREATE_NO_WINDOW
# carimba cada quadro com o relógio do PC (em microssegundos) no instante em que ele é capturado
STAMP = "settb=AVTB,setpts=RTCTIME"


@dataclass
class Seg:
    path: Path
    t0: float                  # horário (time.time()) do primeiro quadro
    t1: float                  # horário do fim


# ---------------------------------------------------------------- qual codificador a placa tem
_enc_cache: dict[str, str | None] = {}


def pick_encoder() -> str | None:
    """Primeiro que funcionar de verdade: NVIDIA (nvenc), AMD (amf), Intel (qsv), Windows (Media Foundation)."""
    if "v" in _enc_cache:
        return _enc_cache["v"]
    for enc in ("h264_nvenc", "h264_amf", "h264_qsv", "h264_mf"):
        try:
            r = subprocess.run([str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                                "testsrc2=size=640x360:rate=30", "-t", "0.5", "-pix_fmt", "yuv420p", "-c:v", enc,
                                "-f", "null", "NUL"], capture_output=True, timeout=20, creationflags=NOWIN)
            if r.returncode == 0:
                _enc_cache["v"] = enc
                log.info("codificador de vídeo: %s", enc)
                return enc
        except Exception:
            log.debug("teste do codificador %s falhou", enc, exc_info=True)
    _enc_cache["v"] = None
    return None


def _enc_args(enc: str, quality: str, fps: int) -> list[str]:
    cq, cap = QUALITY.get(quality, QUALITY["alta"])
    gop = ["-g", str(fps * 10), "-bf", "0", "-force_key_frames", f"expr:gte(t,n_forced*{SEG})"]
    if enc == "h264_nvenc":
        return ["-c:v", enc, "-preset", "p4", "-tune", "hq", "-rc", "vbr", "-cq", str(cq), "-b:v", "0",
                "-maxrate", cap, "-bufsize", cap, "-forced-idr", "1", *gop]
    if enc == "h264_amf":
        return ["-c:v", enc, "-quality", "balanced", "-rc", "qvbr", "-qvbr_quality_level", str(cq),
                "-maxrate", cap, *gop]
    if enc == "h264_qsv":
        return ["-c:v", enc, "-preset", "medium", "-global_quality", str(cq), "-maxrate", cap, *gop]
    return ["-c:v", enc, "-rate_control", "quality", "-quality", str(100 - cq * 2), *gop]


class VideoRing:
    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.segs: collections.deque[Seg] = collections.deque()
        self.anchor: float | None = None
        self.err_tail: collections.deque[str] = collections.deque(maxlen=30)
        self.lock = threading.Lock()
        self.cond = threading.Condition(self.lock)
        self.keep = 0
        self.encoder = ""
        self.started_at = 0.0

    # ------------------------------------------------------------ ligar/desligar
    def start(self, fps: int = 60, quality: str = "alta", keep_secs: int = 120) -> None:
        if not paths.FFMPEG.exists():
            raise RuntimeError("FFmpeg não encontrado (pasta ffmpeg do Katana)")
        if self.alive:                              # nunca dois FFmpeg gravando ao mesmo tempo
            self.stop()
        enc = pick_encoder()
        if not enc:
            raise RuntimeError("Nenhum codificador de vídeo funcionou nesta placa")
        self.encoder = enc
        self._clean()
        paths.CLIPBUF.mkdir(parents=True, exist_ok=True)
        self.keep = int(keep_secs / SEG) + 3
        wrap = self.keep + 30                       # folga: um pedaço só é reescrito bem depois de sair da lista
        if FAKE:
            src = (f"testsrc2=size=1280x720:rate={fps},realtime,{STAMP},"
                   f"drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='lt(mod(t,1),0.1)',format=yuv420p")
        else:
            src = f"ddagrab=output_idx=0:framerate={fps}:draw_mouse=1,{STAMP}"
            if enc != "h264_nvenc":                 # nvenc lê direto da memória da placa; os outros precisam baixar
                src += ",hwdownload,format=bgra,format=nv12"
        cmd = [str(paths.FFMPEG), "-hide_banner", "-loglevel", "info", "-nostats",
               "-f", "lavfi", "-i", src,
               # mantém o horário real de cada quadro (sem isso o FFmpeg "reconta" os quadros e o vídeo escorrega)
               "-fps_mode", "passthrough", "-enc_time_base", "-1",
               *_enc_args(enc, quality, fps),
               "-f", "segment", "-segment_time", str(SEG), "-segment_format", "mpegts",
               "-segment_wrap", str(wrap), "-reset_timestamps", "0",
               "-segment_list", "pipe:1", "-segment_list_type", "csv",
               str(paths.CLIPBUF / "seg%04d.ts")]
        self.segs.clear()
        self.anchor = None
        self.err_tail.clear()
        self.started_at = time.time()
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=NOWIN)
        threading.Thread(target=self._read_err, args=(self.proc,), name="clips-ffmpeg-err", daemon=True).start()
        threading.Thread(target=self._read_list, args=(self.proc,), name="clips-ffmpeg-list", daemon=True).start()

    def stop(self) -> None:
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                p.stdin.write("q")
                p.stdin.flush()
                p.wait(4)
            except Exception:
                p.kill()
                p.wait(4)
        with self.cond:
            self.segs.clear()
            self.cond.notify_all()
        self._clean()

    def _clean(self) -> None:
        if paths.CLIPBUF.exists():
            shutil.rmtree(paths.CLIPBUF, ignore_errors=True)

    @property
    def alive(self) -> bool:
        return bool(self.proc and self.proc.poll() is None)

    @property
    def last_error(self) -> str:
        lines = [x for x in self.err_tail if "rror" in x or "failed" in x.lower() or "Cannot" in x]
        return (lines or list(self.err_tail) or ["?"])[-1].strip()

    # ------------------------------------------------------------ leitura do FFmpeg
    def _read_err(self, p: subprocess.Popen) -> None:
        for line in p.stderr:
            self.err_tail.append(line.rstrip())
            if self.anchor is None:
                m = re.search(r"start: (-?\d+\.\d+)", line)
                if m:
                    self.anchor = float(m.group(1))     # horário do 1º quadro = tempo 0 do vídeo

    def _read_list(self, p: subprocess.Popen) -> None:
        for line in p.stdout:
            parts = line.strip().rsplit(",", 2)
            if len(parts) != 3:
                continue
            for _ in range(50):                        # o "start:" aparece no stderr logo no começo
                if self.anchor is not None:
                    break
                time.sleep(0.02)
            if self.anchor is None:
                continue
            try:
                name, s0, s1 = parts[0], float(parts[1]), float(parts[2])
            except ValueError:
                continue
            with self.cond:
                self.segs.append(Seg(paths.CLIPBUF / Path(name).name, self.anchor + s0, self.anchor + s1))
                while len(self.segs) > self.keep:
                    self.segs.popleft()
                self.cond.notify_all()

    # ------------------------------------------------------------ para salvar
    @property
    def buffered(self) -> float:
        with self.lock:
            return (self.segs[-1].t1 - self.segs[0].t0) if self.segs else 0.0

    def take(self, t_end: float, secs: float, timeout: float = 3.0) -> list[Seg]:
        """Pedaços que cobrem [t_end - secs, t_end]. Espera o pedaço que está sendo gravado fechar."""
        deadline = time.time() + timeout
        with self.cond:
            while (not self.segs or self.segs[-1].t1 < t_end - 0.05) and time.time() < deadline:
                self.cond.wait(0.1)
            return [s for s in self.segs if s.t1 > t_end - secs and s.t0 < t_end]


def build_clip(segs: list[Seg], t_end: float, audio: list[tuple[str, str]], out: Path) -> float:
    """Junta os pedaços (sem recodificar o vídeo) com as faixas de som [(wav, nome), ...]. A primeira é a
    que os players tocam (padrão); as outras ficam separadas para o editor. Devolve a duração."""
    v0 = segs[0].t0
    dur = min(t_end, segs[-1].t1) - v0
    cmd = [str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-y",
           "-i", "concat:" + "|".join(str(s.path) for s in segs)]
    for wav, _ in audio:
        cmd += ["-i", wav]
    cmd += ["-map", "0:v:0"]
    for i in range(len(audio)):
        cmd += ["-map", f"{i + 1}:a:0"]
    cmd += ["-t", f"{dur:.3f}", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k"]
    for i, (_, title) in enumerate(audio):
        cmd += [f"-metadata:s:a:{i}", f"title={title}", f"-metadata:s:a:{i}", f"handler_name={title}",
                f"-disposition:a:{i}", "default" if i == 0 else "0"]
    part = out.with_name("~" + out.stem + ".tmp")          # só vira .mp4 quando estiver completo
    cmd += ["-movflags", "+faststart", "-f", "mp4", str(part)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=120, creationflags=NOWIN)
    if r.returncode != 0:
        part.unlink(missing_ok=True)
        raise RuntimeError("FFmpeg: " + (r.stderr.strip().splitlines() or ["falhou"])[-1])
    os.replace(part, out)
    return dur
