"""Clipes: grava a tela o tempo todo (só os últimos minutos, numa pasta temporária) e um atalho salva um MP4
com o vídeo e o som: uma faixa com tudo junto (a que os players tocam) e, separadas para o editor,
Jogo (captura só do programa em tela cheia), Outros sons e Microfone. Nada é postado: fica na pasta Katana Clipes."""
from __future__ import annotations

import logging
import os
import threading
import time
import winsound
from datetime import datetime

from ...core import audiohub, capture, gameinfo, notify, paths
from ...core.hotkeys import CHOICES, hotkeys, label
from ...core.hotkeys import normalize as hotkeys_normalize
from ...core.modules import Module, change_hotkey, duration_field, hotkey_field, parse_secs
from . import ingame
from .longrec import LongRec
from .recorder import VideoRing, build_clip

log = logging.getLogger("katana.clips")

DEFAULT_HK = "ctrl+alt+f9"       # o Replay de Áudio usa Ctrl+Alt+F10
DEFAULT_REC_HK = "ctrl+alt+f8"   # gravação longa: aperta para começar, aperta de novo para terminar
QUALITIES = {"alta": "Alta (arquivo maior)", "media": "Média", "leve": "Leve (arquivo menor)"}
RETARGET_EVERY = 1.0             # "só o jogo"/"janela": de quanto em quanto tempo confere se o alvo mudou
STALL_SECS = 3.0                 # janela sem mandar quadro há tanto tempo: segue com a última imagem dela
RETRY_SECS = 10.0                # imagem parada por "stall": tenta a janela de novo de tempos em tempos


def fmt_secs(s: int) -> str:
    m, s = divmod(int(s), 60)
    if not m:
        return f"{s} s"
    return f"{m} min" + (f" {s} s" if s else "")


class _NoAudio:
    """Enquanto os Clipes estão desligados (nada de captura)."""
    proc = None
    alive = False
    lv = {"buf": 0.0, "pc": -120.0, "mic": -120.0}
    lv_at = 0.0
    game = ""
    discord = False

    def cmd(self, text: str, timeout: float = 10.0) -> str:
        raise RuntimeError("a captura de som não está rodando")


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
        self.audio: audiohub.Hub | _NoAudio = _NoAudio()   # captura de som (dividida com o Replay)
        self._hid: int | None = None
        self._stopping = False
        self.saving = False
        self.save_error = ""
        self.last_file = ""
        self.last_at = 0.0
        self.restarts = 0
        self._vlock = threading.Lock()      # reiniciar a gravação: um de cada vez (ajuste x vigia)
        self.rec = LongRec(self)
        self._rec_hid: int | None = None
        self.target: capture.Target | None = None    # o que está sendo gravado agora
        self._win_runs: dict[int, set[int]] = {}      # hwnd -> rodadas que gravaram essa janela (para a imagem parada)
        self._retry_at = 0.0

    # ------------------------------------------------------------ config
    def _get(self, key, default):
        return self.cfg.get(key, default)

    @property
    def secs(self) -> int:
        return self._get("secs", 30)

    @property
    def combo(self) -> str:
        return self._get("hotkey", DEFAULT_HK)

    @property
    def rec_combo(self) -> str:
        return self._get("rec_hotkey", DEFAULT_REC_HK)

    def _register_rec(self) -> None:
        """O atalho da gravação longa. Se outro programa já usa, os Clipes funcionam assim mesmo (avisa)."""
        try:
            self._rec_hid = hotkeys.register(self.rec_combo, self.rec.toggle)
        except RuntimeError:
            self._rec_hid = None
            notify.show(f"{label(self.rec_combo)} já é de outro programa: escolha outro atalho para a gravação longa "
                        "em Ferramentas → Clipes.")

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

    def _join(self) -> None:
        mic = self._get("mic", "") if self._get("with_mic", True) else None
        keep = max(self.secs + 4, 45) if self.rec.active else self.secs + 4   # folga para os pedaços da gravação longa
        self.audio = audiohub.pool.join(self.id, keep=keep, mic=mic, games=True, notify=self.notify_changed)

    def _send_keep(self) -> None:
        """A gravação guarda um pouco mais do que o tempo do clipe (o atalho pode chegar no meio de um pedaço)."""
        self.video.set_keep(self.secs + 2)
        if self.running or not isinstance(self.audio, _NoAudio):
            try:
                self._join()
            except Exception:
                log.debug("keep", exc_info=True)

    def _send_mic(self) -> None:
        if self.running or not isinstance(self.audio, _NoAudio):
            try:
                self._join()
            except Exception:
                log.debug("mic", exc_info=True)

    # ------------------------------------------------------------ o que gravar
    @property
    def cap_mode(self) -> str:
        v = str(self._get("capture", "screen"))
        return "window" if v.startswith("window:") else v if v in ("screen", "game") else "screen"

    @property
    def cap_window(self) -> str:
        v = str(self._get("capture", ""))
        return v.split(":", 1)[1] if v.startswith("window:") else ""

    def _want(self) -> capture.Target | None:
        """O que gravar agora. Jogo/janela minimizado (Alt+Tab em tela cheia) ou que parou de mandar quadros:
        segue com a ÚLTIMA IMAGEM dele, não com a área de trabalho, até ele voltar."""
        try:
            want = capture.resolve(self.cap_mode, self.cap_window, self.audio.game, str(self._get("monitor", "")),
                                   int(self._get("fps", 60)))
        except Exception:  # noqa: BLE001
            log.debug("alvo da captura", exc_info=True)
            return None
        if want is None or want.kind != "window":
            return want
        cur = self.target
        same = cur is not None and cur.hwnd == want.hwnd
        if want.minimized:
            return cur if same and cur.kind == "freeze" and cur.why == "min" else self._freeze(want, "min")
        if same and cur.kind == "freeze" and cur.why == "stall":
            back = time.monotonic() >= self._retry_at or (capture.foreground(want.hwnd) and not cur.fg)
            return want if back else cur
        if same and cur.kind == "window" and cur.key == want.key and self.video.stale() > STALL_SECS:
            return self._freeze(want, "stall")
        return want

    def _freeze(self, t: capture.Target, why: str) -> capture.Target:
        has = self.video.save_still(self._win_runs.get(t.hwnd, set()))
        self._retry_at = time.monotonic() + RETRY_SECS
        return capture.freeze(t, has, why)

    def _start_video(self, keep_old: bool = False, target: capture.Target | None = None) -> None:
        with self._vlock:
            if self._stopping:                 # desligaram enquanto esperava a vez
                return
            t = target or self._want()
            self.video.start(fps=int(self._get("fps", 60)), quality=self._get("quality", "alta"), keep_secs=self.secs + 2,
                             keep_old=keep_old, source=t.src if t else "")
            if t != self.target:
                what = {"freeze": "imagem parada de ", "window": "janela de "}.get(t.kind, "") if t else ""
                log.info("gravando: %s%s", what, t.label if t else "monitor principal")
            self.target = t
            if t is not None and t.kind == "window":
                self._win_runs.setdefault(t.hwnd, set()).add(self.video.run)

    # ------------------------------------------------------------ ligar/desligar
    def start(self) -> None:
        if not paths.FFMPEG.exists():
            raise RuntimeError("Falta o FFmpeg na pasta do Katana (ffmpeg\\ffmpeg.exe)")
        self._stopping = False
        self.restarts = 0
        self._hid = self._register()
        try:
            self._start_video()
            self.video.set_keep(self.secs + 2)
            self._join()
            self._register_rec()
        except Exception:
            self.video.stop()
            audiohub.pool.leave(self.id)
            self.audio = _NoAudio()
            hotkeys.unregister(self._hid)
            self._hid = None
            raise
        threading.Thread(target=self._watchdog, name="clips-watch", daemon=True).start()

    def stop(self) -> None:
        self.rec.finish_now()                  # gravação longa em andamento: salva antes de desligar
        self._stopping = True
        if self._hid is not None:
            hotkeys.unregister(self._hid)
            self._hid = None
        if self._rec_hid is not None:
            hotkeys.unregister(self._rec_hid)
            self._rec_hid = None
        with self._vlock:
            self.video.stop()
        audiohub.pool.leave(self.id)
        self.audio = _NoAudio()

    def _watchdog(self) -> None:
        """Se a gravação cair, abre de novo na hora, SEM perder o que já estava gravado (o Windows derruba a
        captura quando a tela troca de modo: tela cheia, Alt+Tab, resolução, UAC). Se continuar caindo, vai
        esperando mais entre as tentativas (até 10 s), mas nunca desiste sozinho."""
        fails = 0
        next_try = 0.0
        next_look = time.monotonic() + RETARGET_EVERY
        while not self._stopping:
            time.sleep(0.25)
            if self._stopping:
                break
            # "só o jogo"/"uma janela": o jogo abriu, fechou, minimizou ou foi para outro monitor -> troca o que
            # grava. O que já foi gravado continua valendo (keep_old), e o tamanho do vídeo não muda.
            if self.cap_mode != "screen" and self.video.alive and time.monotonic() >= next_look:
                next_look = time.monotonic() + RETARGET_EVERY
                want = self._want()
                if want is not None and want != self.target and not self._vlock.locked():
                    log.info("captura muda: %s -> %s", self.target.label if self.target else "?", want.label)
                    try:
                        self._start_video(keep_old=True, target=want)
                    except Exception:  # noqa: BLE001
                        log.warning("não deu para trocar a captura", exc_info=True)
                    self.notify_changed()
                continue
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

    # ------------------------------------------------------------ salvar
    def ingame(self, title: str, sub: str = "", kind: str = "ok", secs: float = 2.6) -> None:
        """Aviso por cima do jogo (dá para desligar nos ajustes). Nunca atrapalha o salvar."""
        if self._get("ingame", True):
            try:
                ingame.show(title, sub, kind, secs)
            except Exception:  # noqa: BLE001
                log.debug("aviso no jogo", exc_info=True)

    def save(self) -> None:
        if not self.running or self.saving:
            return
        self.saving = True
        self.notify_changed()
        t_end = time.time()            # o momento do atalho, não o de quando a thread começar
        self.ingame("Salvando clipe…", f"Últimos {fmt_secs(self.secs)}", "busy", secs=60)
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
            game = gameinfo.nice_name(self.audio.game)
            dur = build_clip(segs, t_end, audio, out, {"kind": "clip", "game": game} if game else {"kind": "clip"})
            self.last_file, self.last_at, self.save_error = str(out), time.time(), ""
            log.info("clipe salvo: %s (%.1f s)", out.name, dur)
            if self._get("beep", True):
                winsound.MessageBeep(winsound.MB_OK)
            self.ingame("Clipe salvo", " · ".join(x for x in (fmt_secs(round(dur)), game) if x))
            notify.show(f"Clipe salvo: {dur:.0f} s\n{out.name}")
        except Exception as e:  # noqa: BLE001
            self.save_error = f"Não salvou: {e}"
            log.exception("clipe não salvou")
            winsound.MessageBeep(winsound.MB_ICONHAND)
            self.ingame("Não salvou", str(e), "error", secs=4)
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
        if self.rec.saving:
            return "Salvando a gravação longa…", "ok"
        if self.rec.active:
            return f"Gravação longa rodando · {label(self.rec_combo)} termina", "ok"
        if self.rec.error:
            return self.rec.error, "warn"
        if self.saving:
            return "Salvando o clipe…", "ok"
        if self.save_error:
            return self.save_error, "warn"
        hk = label(self.combo)
        if self.last_file and time.time() - self.last_at < 120:
            return f"Salvo às {datetime.fromtimestamp(self.last_at):%H:%M:%S} · {hk} salva de novo", "ok"
        game = self.audio.game.rsplit(".", 1)[0] if self.audio.game else ""
        extra = (f" · som do jogo: {game}" if game else "") + (" · Discord separado" if self.audio.discord else "")
        t = self.target
        where = "" if not t or self.cap_mode == "screen" else \
            f" · gravando: {t.label} (fora da tela: última imagem)" if t.kind == "freeze" else f" · gravando: {t.label}"
        return f"Gravando · {hk} salva os últimos {fmt_secs(self.secs)}{where}{extra}", "ok"

    def live(self) -> dict | None:
        if not self.running:
            return None
        stale = time.monotonic() - self.audio.lv_at > 1.0
        with_mic = bool(self._get("with_mic", True))
        return {"buf": self.video.buffered, "secs": self.secs, "game": self.audio.game,
                "rec": round(self.rec.secs, 1) if self.rec.active else (-1 if self.rec.saving else 0),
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
            {**hotkey_field(self.rec_combo), "key": "rec_hotkey", "label": "Gravação longa (começa e termina)"},
            {"key": "quality", "label": "Qualidade", "type": "select", "value": self._get("quality", "alta"),
             "options": [{"value": k, "label": v} for k, v in QUALITIES.items()]},
            {"key": "fps", "label": "Quadros por segundo", "type": "select", "value": str(self._get("fps", 60)),
             "options": [{"value": "60", "label": "60 (mais suave)"}, {"value": "30", "label": "30 (mais leve)"}]},
            *self._capture_fields(),
            {"key": "mic", "label": "Microfone", "type": "select", "value": self._get("mic", "") or (mics[0] if mics else ""),
             "options": [{"value": m, "label": m} for m in mics] or [{"value": "", "label": "nenhum encontrado"}]},
            {"key": "with_mic", "label": "Gravar minha voz (faixa separada)", "type": "bool",
             "value": bool(self._get("with_mic", True))},
            {"key": "auto_volume", "label": "Volume automático (som baixo sobe)", "type": "bool",
             "value": bool(self._get("auto_volume", True))},
            {"key": "beep", "label": "Bipe ao salvar", "type": "bool", "value": bool(self._get("beep", True))},
            {"key": "ingame", "label": "Aviso na tela do jogo ao salvar", "type": "bool",
             "value": bool(self._get("ingame", True)),
             "note": "Um aviso rápido no topo da tela. Não aparece nos clipes. Na tela cheia exclusiva antiga não aparece "
                     "(o bipe confirma)."},
            {"key": "save_now", "label": "Salvar agora", "type": "button"},
            {"key": "open_folder", "label": "Abrir pasta dos clipes", "type": "button"},
        ]

    def _capture_fields(self) -> list[dict]:
        try:
            mons = capture.monitors()
            wins = capture.windows()
        except Exception:  # noqa: BLE001
            log.debug("lista de telas/janelas", exc_info=True)
            mons, wins = [], []
        cur = str(self._get("capture", "screen"))
        opts = [{"value": "screen", "label": "Tela inteira (o monitor escolhido abaixo)"},
                {"value": "game", "label": "Só o jogo (acha sozinho; sem jogo, grava a tela)"}]
        seen = set()
        for w in sorted(wins, key=lambda w: -w.area):
            k = w.exe.lower()
            if k in seen:
                continue
            seen.add(k)
            opts.append({"value": f"window:{w.exe}", "label": f"Janela: {gameinfo.info(w.exe)['name']}"})
        if cur.startswith("window:") and cur.split(":", 1)[1].lower() not in seen:
            opts.append({"value": cur, "label": f"Janela: {gameinfo.nice_name(cur.split(':', 1)[1])} (fechada agora)"})
        mon = capture.pick_monitor(str(self._get("monitor", "")), mons)
        note = {"screen": "Grava tudo o que aparece no monitor: jogo, Discord, navegador, notificações.",
                "game": "Grava só a janela do jogo que o Katana reconhecer (tela cheia ou sem borda). Janelas por "
                        "cima dele não aparecem. No Alt+Tab o jogo continua no vídeo (se ele parar de desenhar, fica "
                        "a última imagem dele) e o som segue. Sem jogo aberto, grava o monitor.",
                "window": "Grava só essa janela, mesmo com outras por cima. Minimizada, fica a última imagem dela; "
                          "fechada, grava o monitor."}
        return [
            {"key": "capture", "label": "O que gravar", "type": "select", "value": cur if any(o["value"] == cur for o in opts)
             else "screen", "options": opts, "note": note[self.cap_mode]},
            {"key": "monitor", "label": "Monitor", "type": "select", "value": mon.device if mon else "",
             "options": [{"value": m.device, "label": capture.monitor_label(m)} for m in mons]
             or [{"value": "", "label": "nenhum encontrado"}],
             "note": "O vídeo sai do tamanho desse monitor." if len(mons) > 1 else ""},
        ]

    def set_setting(self, key: str, value) -> None:
        if key == "secs":
            self.cfg["secs"] = parse_secs(value)
            if self.running:
                self._send_keep()
        elif key == "hotkey":
            if hotkeys_normalize(value) == self.rec_combo:
                raise ValueError("Esse atalho já é o da gravação longa. Escolha outro.")
            _, self._hid = change_hotkey(self, value, self.save, self.combo, self._hid)
        elif key == "rec_hotkey":
            if hotkeys_normalize(value) == self.combo:
                raise ValueError("Esse atalho já é o de salvar o clipe. Escolha outro.")
            hk = self.cfg.get("hotkey")
            _, self._rec_hid = change_hotkey(self, value, self.rec.toggle, self.rec_combo, self._rec_hid)
            self.cfg["rec_hotkey"] = self.cfg.pop("hotkey")         # change_hotkey grava em "hotkey"
            if hk is not None:
                self.cfg["hotkey"] = hk
            self.config.save()
        elif key == "rec_toggle":
            self.rec.toggle()
        elif key in ("quality", "fps"):
            if (key == "quality" and value not in QUALITIES) or (key == "fps" and str(value) not in ("30", "60")):
                raise ValueError(value)
            self.cfg[key] = value if key == "quality" else int(value)
            if self.running:                       # recomeça a gravação com o novo ajuste
                self.rec.finish_now()              # (uma gravação longa rodando é salva antes)
                self._start_video()                # (o start fecha a gravação anterior antes)
        elif key in ("capture", "monitor"):
            value = str(value)
            if key == "capture" and not (value in ("screen", "game") or (value.startswith("window:") and len(value) > 7)):
                raise ValueError(value)
            if key == "monitor" and value not in {m.device for m in capture.monitors()}:
                raise ValueError("Esse monitor não está ligado agora.")
            self.cfg[key] = value
            self.config.save()
            if self.running:                       # troca na hora; o replay já gravado continua valendo
                self._start_video(keep_old=True)
        elif key in ("with_mic", "beep", "auto_volume", "ingame"):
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
