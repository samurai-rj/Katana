"""Clipes: grava a tela o tempo todo (só os últimos minutos, numa pasta temporária) e um atalho salva um MP4
com o vídeo e o som: uma faixa com tudo junto (a que os players tocam) e, separadas para o editor,
Jogo (captura só do programa em tela cheia), Outros sons e Microfone. Nada é postado: fica na pasta Katana Clipes."""
from __future__ import annotations

import logging
import os
import queue
import subprocess
import sys
import threading
import time
import winsound
from datetime import datetime

from ...core import notify, paths
from ...core.hotkeys import CHOICES, hotkeys, label
from ...core.modules import Module, change_hotkey, duration_field, hotkey_field, parse_secs
from .recorder import VideoRing, build_clip

log = logging.getLogger("katana.clips")

DEFAULT_HK = "ctrl+alt+f9"       # o Replay de Áudio usa Ctrl+Alt+F10
QUALITIES = {"alta": "Alta (arquivo maior)", "media": "Média", "leve": "Leve (arquivo menor)"}


def fmt_secs(s: int) -> str:
    m, s = divmod(int(s), 60)
    if not m:
        return f"{s} s"
    return f"{m} min" + (f" {s} s" if s else "")


class AudioWorker:
    """O mesmo processo do Replay de Áudio (som do PC + mic na memória), só que pedindo faixas por horário."""

    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.replies: queue.Queue = queue.Queue()
        self.lock = threading.Lock()
        self.lv = {"buf": 0.0, "pc": -120.0, "mic": -120.0}
        self.game = ""
        self.lv_at = 0.0
        self.game = ""
        self.discord = False

    def spawn(self) -> None:
        cmd = [sys.executable, "--worker", "replay"] if paths.FROZEN else \
            [sys.executable, "-m", "katana", "--worker", "replay"]
        self.proc = subprocess.Popen(cmd, cwd=str(paths.ROOT), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, encoding="utf-8", bufsize=1,
                                     creationflags=subprocess.CREATE_NO_WINDOW)
        self.replies = queue.Queue()
        threading.Thread(target=self._reader, args=(self.proc, self.replies), name="clips-audio", daemon=True).start()

    def _reader(self, proc, replies) -> None:
        for line in proc.stdout:
            line = line.strip()
            if line.startswith("lv "):
                try:
                    b, p, m = (float(v) for v in line[3:].split())
                    self.lv, self.lv_at = {"buf": b, "pc": p, "mic": m}, time.monotonic()
                except ValueError:
                    pass
            elif line.startswith("game "):
                g = line[5:].strip()
                self.game = "" if g == "-" else g
                log.info("som do jogo: %s", self.game or "nenhum jogo em tela cheia")
            elif line.startswith("discord "):
                self.discord = line.endswith("on")
                log.info("Discord %s", "separado em faixa própria" if self.discord else "fechado")
            elif line.startswith("log "):
                log.warning("áudio dos clipes: %s", line[4:])
            else:
                replies.put(line)

    @property
    def alive(self) -> bool:
        return bool(self.proc and self.proc.poll() is None)

    def cmd(self, text: str, timeout: float = 10.0) -> str:
        with self.lock:
            if not self.alive:
                raise RuntimeError("a captura de som não está rodando")
            while not self.replies.empty():
                self.replies.get_nowait()
            self.proc.stdin.write(text + "\n")
            self.proc.stdin.flush()
            try:
                return self.replies.get(timeout=timeout)
            except queue.Empty:
                raise RuntimeError("a captura de som não respondeu") from None

    def stop(self) -> None:
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                p.stdin.write("quit\n")
                p.stdin.flush()
                p.wait(2)
            except Exception:
                p.kill()
        self.lv = {"buf": 0.0, "pc": -120.0, "mic": -120.0}
        self.game = ""
        self.discord = False


class Clips(Module):
    id = "clips"
    name = "Clipes"
    desc = ("Grava a tela o tempo todo, guardando só os últimos minutos. Aconteceu algo bom no jogo? "
            "Aperte o atalho e vira um vídeo MP4 no seu PC, com o som do jogo, o Discord, os outros sons e a "
            "sua voz em faixas separadas.")
    icon = "clips"
    category = "video"
    hint = ("Usa o chip de vídeo da placa: quase não pesa no jogo. Os últimos minutos ficam numa pasta temporária "
            "e são apagados ao desligar; nada é enviado para a internet.")

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self.video = VideoRing()
        self.audio = AudioWorker()
        self._hid: int | None = None
        self._stopping = False
        self.saving = False
        self.save_error = ""
        self.last_file = ""
        self.last_at = 0.0
        self.restarts = 0
        self._vlock = threading.Lock()      # reiniciar a gravação: um de cada vez (ajuste x vigia)

    # ------------------------------------------------------------ config
    def _get(self, key, default):
        return self.cfg.get(key, default)

    @property
    def secs(self) -> int:
        return self._get("secs", 30)

    @property
    def combo(self) -> str:
        return self._get("hotkey", DEFAULT_HK)

    def _register(self) -> int:
        try:
            return hotkeys.register(self.combo, self.save)
        except RuntimeError:
            if "hotkey" in self.cfg:
                raise
            for alt in CHOICES:
                if alt == self.combo:
                    continue
                try:
                    hid = hotkeys.register(alt, self.save)
                except RuntimeError:
                    continue
                self.cfg["hotkey"] = alt
                self.config.save()
                notify.show(f"{label(DEFAULT_HK)} já era de outro programa; os Clipes vão usar {label(alt)}.")
                return hid
            raise

    def _setup_audio(self) -> None:
        self._send_keep()
        self._send_mic()
        try:
            self.audio.cmd("games 1")
        except Exception:
            log.debug("games", exc_info=True)

    def _send_keep(self) -> None:
        """A gravação guarda um pouco mais do que o tempo do clipe (o atalho pode chegar no meio de um pedaço)."""
        self.video.set_keep(self.secs + 2)
        try:
            self.audio.cmd(f"keep {self.secs + 4}")
        except Exception:
            log.debug("keep", exc_info=True)

    def _send_mic(self) -> None:
        name = "-" if not self._get("with_mic", True) else self._get("mic", "")
        try:
            self.audio.cmd(f"mic {name}")
        except Exception:
            log.debug("mic", exc_info=True)

    def _start_video(self, keep_old: bool = False) -> None:
        with self._vlock:
            if self._stopping:                 # desligaram enquanto esperava a vez
                return
            self.video.start(fps=int(self._get("fps", 60)), quality=self._get("quality", "alta"), keep_secs=self.secs + 2,
                             keep_old=keep_old)

    # ------------------------------------------------------------ ligar/desligar
    def start(self) -> None:
        if not paths.FFMPEG.exists():
            raise RuntimeError("Falta o FFmpeg na pasta do Katana (ffmpeg\\ffmpeg.exe)")
        self._stopping = False
        self.restarts = 0
        self._hid = self._register()
        try:
            self._start_video()
            self.audio.spawn()
            self._setup_audio()
        except Exception:
            self.video.stop()
            self.audio.stop()
            hotkeys.unregister(self._hid)
            self._hid = None
            raise
        threading.Thread(target=self._watchdog, name="clips-watch", daemon=True).start()

    def stop(self) -> None:
        self._stopping = True
        if self._hid is not None:
            hotkeys.unregister(self._hid)
            self._hid = None
        with self._vlock:
            self.video.stop()
        self.audio.stop()

    def _watchdog(self) -> None:
        """Se a gravação cair, abre de novo na hora, SEM perder o que já estava gravado (o Windows derruba a
        captura quando a tela troca de modo: tela cheia, Alt+Tab, resolução, UAC). Se continuar caindo, vai
        esperando mais entre as tentativas (até 10 s), mas nunca desiste sozinho."""
        fails = 0
        next_try = 0.0
        while not self._stopping:
            time.sleep(0.25)
            if self._stopping:
                break
            if not self.video.alive and not self._vlock.locked():
                if time.monotonic() < next_try:
                    continue
                err = self.video.last_error
                fails += 1
                self.restarts += 1
                if fails <= 3 or fails % 10 == 0:
                    log.warning("gravação dos clipes caiu (%d): %s", fails, err)
                try:
                    self._start_video(keep_old=True)
                    if self.error.startswith("A gravação"):
                        self.error = ""
                except Exception as e:  # noqa: BLE001
                    self.error = f"A gravação está tentando voltar: {e}"
                next_try = time.monotonic() + min(10.0, 0.5 * 2 ** min(fails - 1, 5))
                self.notify_changed()
            elif self.video.run_secs > 10 and fails:
                log.info("gravação dos clipes voltou (%d tentativa(s))", fails)
                fails = 0
            if not self.audio.alive and not self._stopping:
                log.warning("captura de som dos clipes caiu; reabrindo")
                try:
                    self.audio.spawn()
                    self._setup_audio()
                except Exception:
                    log.exception("não reabriu o som dos clipes")
                time.sleep(1)

    # ------------------------------------------------------------ salvar
    def save(self) -> None:
        if not self.running or self.saving:
            return
        self.saving = True
        self.notify_changed()
        t_end = time.time()            # o momento do atalho, não o de quando a thread começar
        threading.Thread(target=self._save, args=(t_end,), name="clips-save", daemon=True).start()

    def _save(self, t_end: float) -> None:
        tmp = paths.CLIPBUF.parent / "clip-tmp"
        try:
            segs = self.video.take(t_end, self.secs)
            if not segs:
                raise RuntimeError("a gravação ainda está começando")
            v0 = segs[0].t0
            v1 = min(t_end, segs[-1].t1)
            tmp.mkdir(parents=True, exist_ok=True)
            for f in tmp.glob("*.wav"):
                f.unlink(missing_ok=True)
            with_mic = bool(self._get("with_mic", True))
            gain = "1.0" if self._get("auto_volume", True) else "=1.0"
            r = self.audio.cmd(f"tracks {v0:.6f} {v1:.6f} {gain} {tmp} {int(with_mic)}", timeout=20)
            if not r.startswith("ok"):
                raise RuntimeError(r[4:] if r.startswith("err ") else r)
            parts = r.split()
            has_game = len(parts) >= 6 and parts[5] == "1"
            has_discord = len(parts) >= 8 and parts[7] == "1"
            log.info("volume automático: jogo %s dB, Discord %s dB, outros sons %s dB, microfone %s dB",
                     parts[2] if has_game else "-", parts[6] if has_discord else "-", parts[3],
                     parts[4] if with_mic else "-")
            audio = [(str(tmp / "mix.wav"), "Tudo junto")]
            if has_game:
                audio += [(str(tmp / "game.wav"), "Jogo")]
            if has_discord:
                audio += [(str(tmp / "discord.wav"), "Discord")]
            audio += [(str(tmp / "other.wav"), "Outros sons" if has_game or has_discord else "Som do PC")]
            if with_mic:
                audio += [(str(tmp / "mic.wav"), "Microfone")]
            paths.CLIPS.mkdir(parents=True, exist_ok=True)
            base = datetime.fromtimestamp(t_end).strftime("Clipe %Y-%m-%d %H-%M-%S")
            out = paths.CLIPS / f"{base}.mp4"
            k = 2
            while out.exists():
                out = paths.CLIPS / f"{base} ({k}).mp4"
                k += 1
            dur = build_clip(segs, t_end, audio, out)
            self.last_file, self.last_at, self.save_error = str(out), time.time(), ""
            log.info("clipe salvo: %s (%.1f s)", out.name, dur)
            if self._get("beep", True):
                winsound.MessageBeep(winsound.MB_OK)
            notify.show(f"Clipe salvo: {dur:.0f} s\n{out.name}")
        except Exception as e:  # noqa: BLE001
            self.save_error = f"Não salvou: {e}"
            log.exception("clipe não salvou")
            winsound.MessageBeep(winsound.MB_ICONHAND)
            notify.show(self.save_error)
        finally:
            for f in ("mix.wav", "game.wav", "discord.wav", "other.wav", "mic.wav"):
                try:
                    (tmp / f).unlink(missing_ok=True)
                except OSError:
                    pass
            self.saving = False
            self.notify_changed()

    # ------------------------------------------------------------ estado
    def status(self):
        if self.error:
            return self.error, "error"
        if not self.running:
            return "Desligado", "off"
        if not self.video.alive:
            return "Reabrindo a gravação…", "warn"
        if self.saving:
            return "Salvando o clipe…", "ok"
        if self.save_error:
            return self.save_error, "warn"
        hk = label(self.combo)
        if self.last_file and time.time() - self.last_at < 120:
            return f"Salvo às {datetime.fromtimestamp(self.last_at):%H:%M:%S} · {hk} salva de novo", "ok"
        game = self.audio.game.rsplit(".", 1)[0] if self.audio.game else ""
        extra = (f" · som do jogo: {game}" if game else "") + (" · Discord separado" if self.audio.discord else "")
        return f"Gravando · {hk} salva os últimos {fmt_secs(self.secs)}{extra}", "ok"

    def live(self) -> dict | None:
        if not self.running:
            return None
        stale = time.monotonic() - self.audio.lv_at > 1.0
        with_mic = bool(self._get("with_mic", True))
        return {"buf": self.video.buffered, "secs": self.secs,
                "pc": -120.0 if stale else self.audio.lv["pc"],
                "mic": -120.0 if stale or not with_mic else self.audio.lv["mic"],
                "with_mic": with_mic, "saving": self.saving}

    def _cost_note(self) -> str:
        """Quanto a gravação ocupa enquanto liga (disco temporário + memória do som), para a pessoa decidir."""
        mbps = {"alta": 20, "media": 12, "leve": 6}.get(self._get("quality", "alta"), 20)   # medido em clipes de jogo reais
        s = self.secs + 2
        disk = s * mbps / 8
        ram = s * 1.05                         # som do PC, mic, jogo, Discord e outros, na memória
        f = lambda mb: f"{mb / 1000:.1f} GB".replace(".", ",") if mb >= 1000 else f"{mb:.0f} MB"
        return f"Enquanto grava: ~{f(disk)} no disco (temporário) e ~{f(ram)} de memória."

    def settings(self) -> list[dict]:
        from ...core import audio
        try:
            mics = audio.list_mics()
        except Exception:
            mics = []
        return [
            duration_field(self.secs, note=self._cost_note()),
            hotkey_field(self.combo),
            {"key": "quality", "label": "Qualidade", "type": "select", "value": self._get("quality", "alta"),
             "options": [{"value": k, "label": v} for k, v in QUALITIES.items()]},
            {"key": "fps", "label": "Quadros por segundo", "type": "select", "value": str(self._get("fps", 60)),
             "options": [{"value": "60", "label": "60 (mais suave)"}, {"value": "30", "label": "30 (mais leve)"}]},
            {"key": "mic", "label": "Microfone", "type": "select", "value": self._get("mic", "") or (mics[0] if mics else ""),
             "options": [{"value": m, "label": m} for m in mics] or [{"value": "", "label": "nenhum encontrado"}]},
            {"key": "with_mic", "label": "Gravar minha voz (faixa separada)", "type": "bool",
             "value": bool(self._get("with_mic", True))},
            {"key": "auto_volume", "label": "Volume automático (som baixo sobe)", "type": "bool",
             "value": bool(self._get("auto_volume", True))},
            {"key": "beep", "label": "Bipe ao salvar", "type": "bool", "value": bool(self._get("beep", True))},
            {"key": "save_now", "label": "Salvar agora", "type": "button"},
            {"key": "open_folder", "label": "Abrir pasta dos clipes", "type": "button"},
        ]

    def set_setting(self, key: str, value) -> None:
        if key == "secs":
            self.cfg["secs"] = parse_secs(value)
            if self.running:
                self._send_keep()
        elif key == "hotkey":
            _, self._hid = change_hotkey(self, value, self.save, self.combo, self._hid)
        elif key in ("quality", "fps"):
            if (key == "quality" and value not in QUALITIES) or (key == "fps" and str(value) not in ("30", "60")):
                raise ValueError(value)
            self.cfg[key] = value if key == "quality" else int(value)
            if self.running:                       # recomeça a gravação com o novo ajuste
                self._start_video()                # (o start fecha a gravação anterior antes)
        elif key in ("with_mic", "beep", "auto_volume"):
            self.cfg[key] = bool(value)
            if key == "with_mic" and self.running:
                self._send_mic()
        elif key == "mic":
            self.cfg["mic"] = str(value)
            if self.running:
                self._send_mic()
        elif key == "save_now":
            self.save()
        elif key == "open_folder":
            paths.CLIPS.mkdir(parents=True, exist_ok=True)
            os.startfile(paths.CLIPS)
        else:
            raise KeyError(key)
