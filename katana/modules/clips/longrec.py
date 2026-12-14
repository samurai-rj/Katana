"""Gravação longa: grava do momento em que a pessoa aperta o atalho até apertar de novo (sem limite de tempo,
só o espaço em disco).

Usa a MESMA captura dos Clipes (nada de segundo FFmpeg gravando a tela):
  vídeo  os pedaços de 1 s que a gravação contínua já faz deixam de ser apagados enquanto grava;
  som    a cada 10 s, o worker de som entrega o pedaço que acabou de passar, em FLAC, faixa por faixa
         (o anel de som na memória continua pequeno: uma gravação de 1 h não ocupa 4 GB de RAM).
No fim, junta tudo num MP4 só (vídeo sem recodificar), com o volume automático decidido uma vez para a
gravação inteira (não muda no meio). Se a resolução da tela mudar no meio, sai em partes.
"""
from __future__ import annotations

import logging
import shutil
import threading
import time
import winsound
from datetime import datetime
from pathlib import Path

from ...core import gameinfo, notify, paths
from .recorder import build_recording

log = logging.getLogger("katana.clips")

CH = 10.0                 # segundos de som por pedaço
LAG = 1.5                 # espera o som chegar antes de pedir o pedaço
MIN_FREE = 3 * 1024 ** 3  # para sozinha (e salva) se o disco ficar com menos que isso
AUTO_TARGET = 10 ** (-3 / 20)
AUTO_MAX = 10 ** (40 / 20)
AUTO_FLOOR = 10 ** (-75 / 20)
MIC_MAX = 10 ** (20 / 20)


def _gain(peak: float, most: float) -> float:
    return 1.0 if peak < AUTO_FLOOR else min(AUTO_TARGET / peak, most)


def free_bytes(p: Path) -> int:
    try:
        return shutil.disk_usage(p).free
    except OSError:
        return 1 << 62


def _say(mod, *a, **k) -> None:
    """Aviso na tela do jogo (se o módulo tiver: nos testes ele é falso)."""
    fn = getattr(mod, "ingame", None)
    if fn:
        fn(*a, **k)


class LongRec:
    def __init__(self, mod) -> None:
        self.mod = mod
        self.active = False
        self.saving = False
        self.t_press = 0.0
        self.origin: float | None = None
        self.k = 0                       # pedaços de som feitos
        self.folder = paths.CLIPBUF.parent / "rec-tmp"
        self.has_game = self.has_discord = False
        self.peak_pc = self.peak_mic = 0.0
        self.with_mic = True
        self.games: dict[str, float] = {}    # jogo -> segundos em que estava aberto
        self.missed = 0
        self.error = ""
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def secs(self) -> float:
        return time.time() - self.t_press if self.active else 0.0

    # ------------------------------------------------------------ ligar/desligar
    def toggle(self) -> None:
        if self.active:
            self.stop()
        else:
            self.start()

    def start(self) -> None:
        with self._lock:
            m = self.mod
            if self.active or self.saving:
                return
            if not m.running or not m.video.alive:
                _say(m, "Gravação longa não começou", "Ligue os Clipes primeiro", "error", secs=4)
                notify.show("Gravação longa: ligue os Clipes primeiro (a gravação usa a mesma captura).")
                return
            free = free_bytes(paths.CLIPBUF.parent)
            if free < MIN_FREE * 2:
                _say(m, "Gravação longa não começou", f"Pouco espaço no disco ({free / 1024 ** 3:.1f} GB)", "error", secs=4)
                notify.show(f"Gravação longa: pouco espaço livre no disco ({free / 1024 ** 3:.1f} GB).")
                return
            shutil.rmtree(self.folder, ignore_errors=True)
            self.folder.mkdir(parents=True, exist_ok=True)
            self.t_press = time.time()
            self.origin = None
            self.k = 0
            self.has_game = self.has_discord = False
            self.peak_pc = self.peak_mic = 0.0
            self.with_mic = bool(m._get("with_mic", True))
            self.games = {}
            self.missed = 0
            self.error = ""
            m.video.hold_start(self.t_press)
            self.active = True
            m._join()                     # o som guarda um pouco mais enquanto grava (folga para os pedaços)
            self._thread = threading.Thread(target=self._loop, name="clips-longrec", daemon=True)
            self._thread.start()
        log.info("gravação longa começou")
        if m._get("beep", True):
            winsound.MessageBeep(winsound.MB_OK)
        from ...core.hotkeys import label
        hk = getattr(m, "rec_combo", "")
        _say(m, "Gravando", f"{label(hk)} de novo para terminar" if hk else "Aperte o atalho de novo para terminar",
             "rec", secs=3.5)
        notify.show("Gravação longa começou. Aperte o atalho de novo para terminar.")
        m.notify_changed()

    def stop(self, why: str = "") -> None:
        with self._lock:
            if not self.active:
                return
            self.active = False
            self.saving = True
        t_end = time.time()
        self.mod.notify_changed()
        _say(self.mod, "Salvando gravação…", why[:1].upper() + why[1:] if why else "", "busy", secs=900)
        threading.Thread(target=self._finish, args=(t_end, why), name="clips-longrec-save", daemon=True).start()

    # ------------------------------------------------------------ pedaços de som
    def _chunk(self, a: float, b: float) -> None:
        sub = self.folder / f"c{self.k:05d}"
        try:
            r = self.mod.audio.cmd(f"rtracks {a:.6f} {b:.6f} {sub} {int(self.with_mic)}", timeout=20)
            if not r.startswith("ok"):
                raise RuntimeError(r)
            p = r.split()
            self.has_game |= p[2] == "1"
            self.has_discord |= p[3] == "1"
            self.peak_pc = max(self.peak_pc, float(p[4]))
            self.peak_mic = max(self.peak_mic, float(p[5]))
        except Exception as e:  # noqa: BLE001
            # o som caiu nesse pedaço: vira silêncio do mesmo tamanho (a imagem continua batendo com o som)
            self.missed += 1
            log.warning("gravação longa: pedaço %d sem som (%s)", self.k, e)
            self._silence(sub, b - a)
        g = self.mod.audio.game
        if g:
            self.games[g] = self.games.get(g, 0.0) + (b - a)
        self.k += 1

    def _silence(self, sub: Path, secs: float) -> None:
        import numpy as np
        import soundfile as sf
        sub.mkdir(parents=True, exist_ok=True)
        n = max(1, int(round(secs * 48000)))
        for name, ch in (("other", 2), ("game", 2), ("discord", 2), ("mic", 1)):
            if name == "mic" and not self.with_mic:
                continue
            sf.write(str(sub / f"{name}.flac"), np.zeros((n, ch), np.float32), 48000, format="FLAC", subtype="PCM_24")

    def _loop(self) -> None:
        while self.active:
            time.sleep(0.25)
            if self.origin is None:
                self.origin = self.mod.video.hold_origin
                continue
            nxt = self.origin + self.k * CH
            if time.time() - LAG >= nxt + CH:
                self._chunk(nxt, nxt + CH)
            if self.k % 6 == 0 and free_bytes(paths.CLIPBUF.parent) < MIN_FREE:
                log.warning("gravação longa: disco quase cheio, terminando")
                self.stop("o disco está quase cheio")
                return

    # ------------------------------------------------------------ salvar
    def _finish(self, t_end: float, why: str) -> None:
        m = self.mod
        try:
            if self._thread:
                self._thread.join(15)
            time.sleep(LAG)                                   # o som dos últimos instantes chegar
            segs = m.video.hold_take(t_end)
            if self.origin is None:
                self.origin = segs[0].t0 if segs else None
            if not segs or self.origin is None:
                raise RuntimeError("a gravação foi curta demais")
            while self.origin + self.k * CH < t_end - 0.05:   # o resto do som, até o fim
                a = self.origin + self.k * CH
                self._chunk(a, min(a + CH, t_end))
            names = ["other", "game", "discord"] + (["mic"] if self.with_mic else [])
            for n in names:
                lines = ["ffconcat version 1.0"]
                for k in range(self.k):
                    f = self.folder / f"c{k:05d}" / f"{n}.flac"
                    lines.append("file '" + str(f).replace("'", "'\\''") + "'")
                (self.folder / f"{n}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
            auto = bool(m._get("auto_volume", True))
            gp = _gain(self.peak_pc, AUTO_MAX) if auto else 1.0
            gm = _gain(self.peak_mic, MIC_MAX) if auto else 1.0
            tracks = []
            if self.has_game:
                tracks.append({"list": self.folder / "game.txt", "title": "Jogo", "gain": gp, "mono": False})
            if self.has_discord:
                tracks.append({"list": self.folder / "discord.txt", "title": "Discord", "gain": gp, "mono": False})
            tracks.append({"list": self.folder / "other.txt", "mono": False, "gain": gp,
                           "title": "Outros sons" if self.has_game or self.has_discord else "Som do PC"})
            if self.with_mic:
                tracks.append({"list": self.folder / "mic.txt", "title": "Microfone", "gain": gm, "mono": True})
            game_exe = max(self.games, key=self.games.get) if self.games else ""
            meta = {"kind": "rec", "game": gameinfo.nice_name(game_exe)} if game_exe else {"kind": "rec"}
            # resolução trocou no meio (jogo em outra resolução): uma parte para cada, um MP4 só não toca direito
            parts: list[list] = []
            for sg in segs:
                size = m.video.run_size.get(sg.run)
                if parts and parts[-1][0] == size:
                    parts[-1][1].append(sg)
                else:
                    parts.append([size, [sg]])
            paths.CLIPS.mkdir(parents=True, exist_ok=True)
            base = datetime.fromtimestamp(self.t_press).strftime("Gravação %Y-%m-%d %H-%M-%S")
            saved, total = [], 0.0
            for i, (_, ps) in enumerate(parts):
                name = base if len(parts) == 1 else f"{base} (parte {i + 1})"
                out = paths.CLIPS / f"{name}.mp4"
                k = 2
                while out.exists():
                    out = paths.CLIPS / f"{name} ({k}).mp4"
                    k += 1
                end = t_end if i == len(parts) - 1 else ps[-1].t1
                total += build_recording(ps, self.origin, end, tracks, out, meta)
                saved.append(out.name)
            m.last_file, m.last_at, m.save_error = str(paths.CLIPS / saved[-1]), time.time(), ""
            log.info("gravação longa salva: %s (%.0f s, %d pedaço(s) de som perdidos, volume PC %+.1f dB, mic %+.1f dB)",
                     ", ".join(saved), total, self.missed, 20 * __import__("math").log10(gp),
                     20 * __import__("math").log10(gm))
            if m._get("beep", True):
                winsound.MessageBeep(winsound.MB_OK)
            mins = int(total // 60)
            from . import fmt_secs
            _say(m, "Gravação salva", " · ".join(x for x in (fmt_secs(round(total)), meta.get("game", "")) if x))
            notify.show((f"Gravação longa terminou ({why}). " if why else "") +
                        f"Salva: {mins} min {int(total % 60)} s\n{saved[-1]}")
        except Exception as e:  # noqa: BLE001
            self.error = f"A gravação longa não salvou: {e}"
            log.exception("gravação longa não salvou")
            winsound.MessageBeep(winsound.MB_ICONHAND)
            _say(m, "A gravação não salvou", str(e), "error", secs=4)
            notify.show(self.error)
        finally:
            m.video.hold_end()
            shutil.rmtree(self.folder, ignore_errors=True)
            self.saving = False
            try:
                if m.running:
                    m._join()                     # o som volta a guardar só o tempo do clipe
            except Exception:  # noqa: BLE001
                pass
            m.notify_changed()

    def finish_now(self, timeout: float = 600) -> None:
        """Termina e espera salvar (ao desligar os Clipes ou trocar qualidade/fps)."""
        if self.active:
            self.stop()
        t = time.time()
        while self.saving and time.time() - t < timeout:
            time.sleep(0.1)
