"""Gravação contínua da tela para os Clipes.

O FFmpeg grava a tela (Desktop Duplication, `ddagrab`) ou uma janela (`gfxcapture`; ver core/capture.py) com o chip de vídeo da placa e corta em pedaços de
1 s numa pasta temporária, reaproveitando sempre os mesmos nomes (só ficam os últimos minutos).
Cada quadro leva o horário do relógio do PC no instante da captura (`setpts=RTCTIME`), então sabemos o horário
exato de cada pedaço e dá para juntar com o som (que o worker de áudio guarda pelo mesmo relógio).

KATANA_CLIPS_FAKE=1: em vez da tela, uma imagem de teste que pisca branca no começo de cada segundo cheio
do relógio (o teste de sincronia confere se o clique do som cai junto do flash).
"""
from __future__ import annotations

import collections
import json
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
GRACE = 15                     # pedaços que saíram da lista e ainda ficam no disco (clipe sendo montado)
QUALITY = {"alta": (21, "40M"), "media": (25, "20M"), "leve": (29, "10M")}   # (cq, teto de bitrate)
NOWIN = subprocess.CREATE_NO_WINDOW
# carimba cada quadro com o relógio do PC (em microssegundos) no instante em que ele é capturado
STAMP = "settb=AVTB,setpts=RTCTIME"
# por que o Windows derrubou a captura (códigos do AcquireNextFrame que aparecem no log)
DXGI_WHY = {
    0x887A0026: "a tela trocou de modo (jogo entrou/saiu de tela cheia, Alt+Tab, resolução, HDR ou UAC)",
    0x887A0005: "a placa de vídeo reiniciou ou o driver foi atualizado",
    0x887A0007: "a placa de vídeo reiniciou (driver travou e voltou)",
    0x887A0020: "erro interno do driver de vídeo",
    0x887A0022: "a tela não está disponível (bloqueada, desligada ou tela de senha)",
    0x80070005: "o Windows bloqueou a captura (tela de senha, UAC ou programa protegido)",
}


@dataclass
class Seg:
    path: Path
    t0: float                  # horário (time.time()) do primeiro quadro
    t1: float                  # horário do fim
    run: int = 0               # qual "rodada" do FFmpeg gravou (muda quando a gravação recomeça)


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
    """Grava a tela em pedaços de 1 s numa pasta temporária, guardando só os últimos minutos.

    Se o FFmpeg cair (o Windows troca o modo da tela: jogo entrando/saindo de tela cheia, Alt+Tab,
    resolução, tela do UAC...), start(keep_old=True) abre uma rodada NOVA numa subpasta e os pedaços já
    gravados continuam valendo: o clipe sai com um pulinho no meio em vez de perder os minutos anteriores."""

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
        self.run = 0
        self.retired: collections.deque[Seg] = collections.deque()   # saíram da lista; apagados com atraso
        self.run_size: dict[int, str] = {}       # rodada -> "1920x1080" (resolução da tela naquela rodada)
        # gravação longa: os pedaços a partir de hold_from ficam guardados (não são apagados) até hold_end()
        self.hold: list[Seg] | None = None
        self.hold_from = 0.0

    # ------------------------------------------------------------ ligar/desligar
    def start(self, fps: int = 60, quality: str = "alta", keep_secs: int = 120, keep_old: bool = False,
              source: str = "") -> None:
        """source: o filtro de captura (core.capture); vazio = monitor principal pelo ddagrab."""
        if not paths.FFMPEG.exists():
            raise RuntimeError("FFmpeg não encontrado (pasta ffmpeg do Katana)")
        if self.alive:                              # nunca dois FFmpeg gravando ao mesmo tempo
            self._end_proc()
        enc = pick_encoder()
        if not enc:
            raise RuntimeError("Nenhum codificador de vídeo funcionou nesta placa")
        self.encoder = enc
        if not keep_old:
            with self.cond:
                self.segs.clear()
                self.retired.clear()
            self.run_size.clear()
            self._clean()
        self.run += 1
        run = self.run
        folder = paths.CLIPBUF / f"r{run}"
        folder.mkdir(parents=True, exist_ok=True)
        self._prune()
        self.set_keep(keep_secs)
        if FAKE:
            src = (f"testsrc2=size=1280x720:rate={fps},realtime,{STAMP},"
                   f"drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='lt(mod(t,1),0.1)',format=yuv420p")
        else:
            src = f"{source or f'ddagrab=output_idx=0:framerate={fps}:draw_mouse=1'},{STAMP}"
            sw = source.startswith(("movie=", "color="))   # imagem parada: quadros comuns, já em nv12
            if enc != "h264_nvenc" and not sw:      # nvenc lê direto da memória da placa; os outros precisam baixar
                src += ",hwdownload,format=bgra,format=nv12"
        cmd = [str(paths.FFMPEG), "-hide_banner", "-loglevel", "info", "-nostats",
               "-f", "lavfi", "-i", src,
               # mantém o horário real de cada quadro (sem isso o FFmpeg "reconta" os quadros e o vídeo escorrega)
               "-fps_mode", "passthrough", "-enc_time_base", "-1",
               *_enc_args(enc, quality, fps),
               "-f", "segment", "-segment_time", str(SEG), "-segment_format", "mpegts",
               "-reset_timestamps", "0",
               "-segment_list", "pipe:1", "-segment_list_type", "csv",
               str(folder / "seg%04d.ts")]
        self.anchor = None
        self.err_tail.clear()
        self.started_at = time.time()
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=NOWIN,
                                     cwd=str(paths.CLIPBUF))
        threading.Thread(target=self._read_err, args=(self.proc, run), name="clips-ffmpeg-err", daemon=True).start()
        threading.Thread(target=self._read_list, args=(self.proc, run, folder), name="clips-ffmpeg-list",
                         daemon=True).start()

    def _end_proc(self) -> None:
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                p.stdin.write("q")
                p.stdin.flush()
                p.wait(4)
            except Exception:
                p.kill()
                p.wait(4)

    def stop(self) -> None:
        self._end_proc()
        with self.cond:
            self.segs.clear()
            self.retired.clear()
            self.cond.notify_all()
        self.run_size.clear()
        self._clean()

    def set_keep(self, keep_secs: float) -> None:
        """Quanto guardar. Pode mudar com a gravação rodando: aumentar não perde nada; diminuir solta o excesso."""
        self.keep = int(keep_secs / SEG) + 3

    def _clean(self) -> None:
        if paths.CLIPBUF.exists():
            shutil.rmtree(paths.CLIPBUF, ignore_errors=True)

    def _prune(self) -> None:
        """Apaga as pastas de rodadas antigas que não têm mais nenhum pedaço na lista."""
        with self.lock:
            used = {sg.run for sg in self.segs} | {sg.run for sg in self.retired} | {self.run} | \
                {sg.run for sg in (self.hold or ())}
        if not paths.CLIPBUF.exists():
            return
        for d in paths.CLIPBUF.iterdir():
            if d.is_dir() and d.name.startswith("r") and d.name[1:].isdigit() and int(d.name[1:]) not in used:
                shutil.rmtree(d, ignore_errors=True)
                self.run_size.pop(int(d.name[1:]), None)

    @property
    def alive(self) -> bool:
        return bool(self.proc and self.proc.poll() is None)

    @property
    def run_secs(self) -> float:
        """Há quanto tempo a rodada atual está gravando (0 se caiu)."""
        return time.time() - self.started_at if self.alive else 0.0

    @property
    def last_error(self) -> str:
        """O motivo da queda. O FFmpeg termina com um genérico ("Error during demuxing"); o que interessa é a
        linha antes, com o código do Windows (ex.: AcquireNextFrame failed: 887a0026), traduzido em português."""
        tail = list(self.err_tail)
        for x in reversed(tail):
            m = re.search(r"AcquireNextFrame failed: (?:0x)?([0-9a-fA-F]+)", x)
            if m:
                code = int(m.group(1), 16) & 0xFFFFFFFF
                why = DXGI_WHY.get(code, "erro do Windows na captura")
                return f"{why} (código {code:08x})"
            if "access denied" in x.lower():
                return "o Windows bloqueou a captura (tela de senha, UAC ou programa protegido)"
        lines = [x for x in tail if "rror" in x or "failed" in x.lower() or "Cannot" in x]
        return (lines or tail or ["?"])[-1].strip()

    # ------------------------------------------------------------ leitura do FFmpeg
    def _read_err(self, p: subprocess.Popen, run: int) -> None:
        for line in p.stderr:
            self.err_tail.append(line.rstrip())
            if self.anchor is None and run == self.run:
                m = re.search(r"start: (-?\d+\.\d+)", line)
                if m:
                    self.anchor = float(m.group(1))     # horário do 1º quadro = tempo 0 do vídeo
            if run not in self.run_size and "Stream #0:0" in line and "Video:" in line:
                m = re.search(r", (\d{2,5}x\d{2,5})", line)
                if m:
                    self.run_size[run] = m.group(1)

    def _read_list(self, p: subprocess.Popen, run: int, folder: Path) -> None:
        anchor = None
        for line in p.stdout:
            parts = line.strip().rsplit(",", 2)
            if len(parts) != 3:
                continue
            for _ in range(50):                        # o "start:" aparece no stderr logo no começo
                if anchor is None and run == self.run:
                    anchor = self.anchor
                if anchor is not None:
                    break
                time.sleep(0.02)
            if anchor is None:
                continue
            try:
                name, s0, s1 = parts[0], float(parts[1]), float(parts[2])
            except ValueError:
                continue
            old_run_gone = False
            drop: list[Seg] = []
            with self.cond:
                sg = Seg(folder / Path(name).name, anchor + s0, anchor + s1, run)
                self.segs.append(sg)
                if self.hold is not None and sg.t1 > self.hold_from:
                    self.hold.append(sg)
                held = {x.path for x in self.hold} if self.hold is not None else set()
                while len(self.segs) > self.keep:
                    self.retired.append(self.segs.popleft())
                # um pedaço que saiu da lista só é apagado GRACE s depois: um clipe sendo montado ainda pode lê-lo
                while len(self.retired) > GRACE:
                    gone = self.retired.popleft()
                    if gone.path not in held:          # da gravação longa: fica até ela ser salva
                        drop.append(gone)
                    old_run_gone |= gone.run != run and not any(x.run == gone.run for x in self.retired)
                self.cond.notify_all()
            for gone in drop:
                try:
                    gone.path.unlink(missing_ok=True)
                except OSError:
                    pass
            if old_run_gone:                           # o último pedaço de uma rodada antiga saiu: apaga a pasta
                self._prune()

    # ------------------------------------------------------------ para salvar
    @property
    def buffered(self) -> float:
        with self.lock:
            return (self.segs[-1].t1 - self.segs[0].t0) if self.segs else 0.0

    def stale(self) -> float:
        """Há quantos segundos a rodada atual não fecha um pedaço (janela que parou de mandar quadros)."""
        with self.lock:
            last = next((s.t1 for s in reversed(self.segs) if s.run == self.run), None)
        if last is None:
            return self.run_secs
        return time.time() - last if self.alive else 0.0

    def save_still(self, runs: set[int]) -> bool:
        """Guarda a última imagem do pedaço mais novo das rodadas `runs` em CLIPBUF/still.png."""
        with self.lock:
            sg = next((s for s in reversed(self.segs) if s.run in runs), None)
        out = paths.CLIPBUF / "still.png"
        out.unlink(missing_ok=True)
        if sg is None:
            return False
        try:
            subprocess.run([str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-y", "-i", str(sg.path),
                            "-update", "1", str(out)], capture_output=True, timeout=15, creationflags=NOWIN)
        except Exception:  # noqa: BLE001
            log.debug("imagem parada", exc_info=True)
        return out.exists() and out.stat().st_size > 0

    def take(self, t_end: float, secs: float, timeout: float = 3.0) -> list[Seg]:
        """Pedaços que cobrem [t_end - secs, t_end]. Espera o pedaço que está sendo gravado fechar."""
        deadline = time.time() + timeout
        with self.cond:
            while (not self.segs or self.segs[-1].t1 < t_end - 0.05) and time.time() < deadline:
                self.cond.wait(0.1)
            got = [s for s in self.segs if s.t1 > t_end - secs and s.t0 < t_end]
        # se a resolução da tela mudou no meio (ex.: jogo em outra resolução), só junta o que tem a mesma
        # resolução do trecho final: um MP4 com tamanhos diferentes não toca direito
        if got:
            last = self.run_size.get(got[-1].run)
            i = len(got)
            while i > 0 and self.run_size.get(got[i - 1].run) == last:
                i -= 1
            got = got[i:]
        return got

    # ------------------------------------------------------------ gravação longa
    def hold_start(self, t: float) -> None:
        """A partir do instante t, nenhum pedaço é apagado (a gravação longa vai precisar de todos)."""
        with self.cond:
            self.hold_from = t
            self.hold = [s for s in self.segs if s.t1 > t] + [s for s in self.retired if s.t1 > t]
            self.hold.sort(key=lambda s: s.t0)

    @property
    def hold_origin(self) -> float | None:
        """Horário do primeiro quadro guardado (o tempo 0 da gravação), quando já se sabe."""
        with self.lock:
            return self.hold[0].t0 if self.hold else None

    def hold_take(self, t_end: float, timeout: float = 4.0) -> list[Seg]:
        """Os pedaços guardados até t_end (espera o pedaço que está sendo gravado fechar)."""
        deadline = time.time() + timeout
        with self.cond:
            while (not self.segs or self.segs[-1].t1 < t_end - 0.05) and time.time() < deadline and self.alive:
                self.cond.wait(0.1)
            return [s for s in (self.hold or []) if s.t0 < t_end and s.path.exists()]

    def hold_end(self) -> None:
        """Solta os pedaços da gravação longa: os que já saíram da lista são apagados agora."""
        with self.cond:
            held, self.hold = self.hold or [], None
            live = {s.path for s in self.segs} | {s.path for s in self.retired}
        for s in held:
            if s.path not in live:
                try:
                    s.path.unlink(missing_ok=True)
                except OSError:
                    pass
        self._prune()


def tag(meta: dict | None) -> list[str]:
    """Etiqueta do Katana no arquivo (jogo, tipo: clipe/gravação/editado), lida de volta pela biblioteca."""
    if not meta:
        return []
    return ["-metadata", "comment=katana:" + json.dumps(meta, ensure_ascii=False, separators=(",", ":"))]


def _video_input(segs: list[Seg], out: Path, tmp_parts: list[Path]) -> list[str]:
    """Entrada de vídeo do FFmpeg com os pedaços emendados (sem recodificar)."""
    lst = out.with_name("~" + out.stem + ".txt")
    tmp_parts.append(lst)
    if len({sg.run for sg in segs}) == 1:
        if len(segs) <= 200:
            return ["-i", "concat:" + "|".join(str(sg.path) for sg in segs)]
        # muitos pedaços (gravação longa): a linha de comando do Windows não aguenta, vai por lista
        lines = ["ffconcat version 1.0"] + ["file '" + str(sg.path).replace("'", "'\\''") + "'" for sg in segs]
        lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return ["-f", "concat", "-safe", "0", "-i", str(lst)]
    # a gravação caiu e voltou no meio. Cada rodada vira um .ts só (pedaços mpegts emendados byte a byte,
    # como o concat: faz) e as rodadas entram no horário em que foram gravadas: a de antes "dura" até a
    # volta (segura a última imagem), assim o som continua batendo com a imagem depois do buraco
    groups: list[list[Seg]] = []
    for sg in segs:
        if groups and groups[-1][-1].run == sg.run:
            groups[-1].append(sg)
        else:
            groups.append([sg])
    lines = ["ffconcat version 1.0"]
    for k, g in enumerate(groups):
        gp = out.with_name(f"~{out.stem}.r{k}.ts")
        tmp_parts.append(gp)
        with open(gp, "wb") as fo:
            for sg in g:
                with open(sg.path, "rb") as fi:
                    shutil.copyfileobj(fi, fo, 1 << 20)
        esc = str(gp).replace("'", "'\\''")
        lines.append(f"file '{esc}'")
        if k + 1 < len(groups):
            lines.append(f"duration {max(g[-1].t1, groups[k + 1][0].t0) - g[0].t0:.6f}")
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ["-f", "concat", "-safe", "0", "-i", str(lst)]


def build_recording(segs: list[Seg], origin: float, t_end: float, tracks: list[dict], out: Path,
                    meta: dict | None = None) -> float:
    """Gravação longa: vídeo dos pedaços + som dos pedaços FLAC (um arquivo-lista por faixa, começando em
    `origin`). tracks = [{"list": lista ffconcat, "title": nome, "gain": ganho, "mono": bool}, ...].
    A faixa "Tudo junto" (a que os players tocam) é feita aqui, somando as outras já no volume final."""
    v0 = segs[0].t0
    dur = min(t_end, segs[-1].t1) - v0
    off = max(0.0, v0 - origin)                  # trecho de som antes do primeiro quadro desta parte
    part = out.with_name("~" + out.stem + ".tmp")
    tmp_parts: list[Path] = []
    cmd = [str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-y", *_video_input(segs, out, tmp_parts)]
    for t in tracks:
        cmd += ["-ss", f"{off:.3f}", "-f", "concat", "-safe", "0", "-i", str(t["list"])]
    flt, mix_in = [], []
    for i, t in enumerate(tracks):
        up = "pan=stereo|c0=c0|c1=c0," if t["mono"] else ""
        flt.append(f"[{i + 1}:a]volume={t['gain']:.6f},asplit=2[t{i}][m{i}]")
        flt.append(f"[m{i}]{up}anull[n{i}]")
        mix_in.append(f"[n{i}]")
    flt.append("".join(mix_in) + (f"amix=inputs={len(tracks)}:normalize=0:dropout_transition=0," if len(tracks) > 1 else "")
               + "alimiter=limit=0.97:level=false[mix]")
    cmd += ["-filter_complex", ";".join(flt), "-map", "0:v:0", "-map", "[mix]"]
    for i in range(len(tracks)):
        cmd += ["-map", f"[t{i}]"]
    cmd += ["-t", f"{dur:.3f}", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k"]
    for i, title in enumerate(["Tudo junto"] + [t["title"] for t in tracks]):
        cmd += [f"-metadata:s:a:{i}", f"title={title}", f"-metadata:s:a:{i}", f"handler_name={title}",
                f"-disposition:a:{i}", "default" if i == 0 else "0"]
    cmd += [*tag(meta), "-movflags", "+faststart", "-f", "mp4", str(part)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=600 + dur, creationflags=NOWIN)
    finally:
        for f in tmp_parts:
            f.unlink(missing_ok=True)
    if r.returncode != 0:
        part.unlink(missing_ok=True)
        raise RuntimeError("FFmpeg: " + (r.stderr.strip().splitlines() or ["falhou"])[-1])
    os.replace(part, out)
    return dur


def build_clip(segs: list[Seg], t_end: float, audio: list[tuple[str, str]], out: Path,
               meta: dict | None = None) -> float:
    """Junta os pedaços (sem recodificar o vídeo) com as faixas de som [(wav, nome), ...]. A primeira é a
    que os players tocam (padrão); as outras ficam separadas para o editor. Devolve a duração."""
    v0 = segs[0].t0
    dur = min(t_end, segs[-1].t1) - v0
    part = out.with_name("~" + out.stem + ".tmp")          # só vira .mp4 quando estiver completo
    tmp_parts: list[Path] = []
    video_in = _video_input(segs, out, tmp_parts)
    cmd = [str(paths.FFMPEG), "-hide_banner", "-loglevel", "error", "-y", *video_in]
    for wav, _ in audio:
        cmd += ["-i", wav]
    cmd += ["-map", "0:v:0"]
    for i in range(len(audio)):
        cmd += ["-map", f"{i + 1}:a:0"]
    cmd += ["-t", f"{dur:.3f}", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k"]
    for i, (_, title) in enumerate(audio):
        cmd += [f"-metadata:s:a:{i}", f"title={title}", f"-metadata:s:a:{i}", f"handler_name={title}",
                f"-disposition:a:{i}", "default" if i == 0 else "0"]
    cmd += [*tag(meta), "-movflags", "+faststart", "-f", "mp4", str(part)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120, creationflags=NOWIN)
    finally:
        for f in tmp_parts:
            f.unlink(missing_ok=True)
    if r.returncode != 0:
        part.unlink(missing_ok=True)
        raise RuntimeError("FFmpeg: " + (r.stderr.strip().splitlines() or ["falhou"])[-1])
    os.replace(part, out)
    return dur
