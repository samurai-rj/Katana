"""Replay de Áudio: guarda os últimos segundos do som do PC (e da sua voz) na memória; um atalho salva."""
from __future__ import annotations

import logging
import os
import threading
import time
import winsound
from datetime import datetime

from ...core import audiohub, notify, paths
from ...core.hotkeys import CHOICES, DEFAULT, hotkeys, label
from ..clips import fmt_secs
from ...core.modules import Module, change_hotkey, duration_field, hotkey_field, parse_secs

log = logging.getLogger("katana.replay")



class Replay(Module):
    id = "replay"
    name = "Replay de Áudio"
    desc = ("Aperte um atalho e salve os últimos segundos do som do PC (call, jogo, live), "
            "com ou sem a sua voz. Vira um MP3 pronto para mandar no Discord.")
    icon = "replay"
    hint = "Fica só na memória do PC: nada é gravado em arquivo até você apertar o atalho."

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self.hub: audiohub.Hub | None = None
        self._hid: int | None = None
        self.last_file = ""
        self.last_at = 0.0
        self.saving = False
        self.save_error = ""

    # ------------------------------------------------------------ config
    def _get(self, key, default):
        return self.cfg.get(key, default)

    @property
    def secs(self) -> int:
        return self._get("secs", 30)

    @property
    def combo(self) -> str:
        return self._get("hotkey", DEFAULT)

    def _register(self) -> int:
        """Registra o atalho escolhido. Se a pessoa nunca escolheu e o padrão estiver ocupado,
        pega o próximo livre da lista (e avisa). Se ela escolheu, respeita e mostra o erro."""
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
                notify.show(f"{label(DEFAULT)} já era de outro programa; o Replay vai usar {label(alt)}.")
                return hid
            raise

    # ------------------------------------------------------------ captura (dividida com os Clipes)
    @property
    def proc(self):
        """O processo de captura que atende o Replay (o mesmo dos Clipes, se o mic for o mesmo)."""
        return self.hub.proc if self.hub else None

    def _join(self) -> None:
        mic = self._get("mic", "") if self._get("with_mic", True) else None
        self.hub = audiohub.pool.join(self.id, keep=self.secs + 2, mic=mic, games=False, notify=self.notify_changed)

    def _send_keep(self) -> None:
        try:
            self._join()
        except Exception:
            log.debug("keep", exc_info=True)

    def _send_mic(self) -> None:
        try:
            self._join()
        except Exception:
            log.debug("mic", exc_info=True)

    def _cmd(self, text: str, timeout: float = 5.0) -> str:
        if not self.hub:
            raise RuntimeError("a captura não está rodando")
        return self.hub.cmd(text, timeout)

    # ------------------------------------------------------------ ligar/desligar
    def start(self) -> None:
        self._hid = self._register()   # primeiro: se não tiver atalho livre, nem abre a captura
        try:
            self._join()
        except Exception:
            hotkeys.unregister(self._hid)
            self._hid = None
            raise

    def stop(self) -> None:
        if self._hid is not None:
            hotkeys.unregister(self._hid)
            self._hid = None
        audiohub.pool.leave(self.id)
        self.hub = None

    # ------------------------------------------------------------ salvar
    def save(self) -> None:
        """Chamado pelo atalho (ou pelo botão). Salva em segundo plano."""
        if not self.running or self.saving:
            return
        self.saving = True
        self.notify_changed()
        threading.Thread(target=self._save, name="replay-save", daemon=True).start()

    def _save(self) -> None:
        secs = self.secs
        base = datetime.now().strftime("Replay %Y-%m-%d %H-%M-%S")
        path = paths.REPLAYS / f"{base}.mp3"
        k = 2
        while path.exists():                       # dois replays no mesmo segundo
            path = paths.REPLAYS / f"{base} ({k}).mp3"
            k += 1
        try:
            mic = "1" if self._get("with_mic", True) else "0"
            gain = self._get("mic_volume", 100) / 100
            r = self._cmd(f"dump {secs} {mic} {gain:.2f} {path}", timeout=30)
            if not r.startswith("ok"):
                raise RuntimeError(r[4:] if r.startswith("err ") else r)
            got = float(r.split()[1])
            self.last_file, self.last_at, self.save_error = str(path), time.time(), ""
            log.info("replay salvo: %s (%.1f s)", path.name, got)
            if self._get("beep", True):
                winsound.MessageBeep(winsound.MB_OK)
            notify.show(f"Replay salvo: {got:.0f} s\n{path.name}")
        except Exception as e:  # noqa: BLE001
            self.save_error = f"Não salvou: {e}"
            log.exception("replay não salvou")
            winsound.MessageBeep(winsound.MB_ICONHAND)
            notify.show(self.save_error)
        finally:
            self.saving = False
            self.notify_changed()

    # ------------------------------------------------------------ estado
    def status(self):
        if self.error:
            return self.error, "error"
        if not self.running:
            return "Desligado", "off"
        if self.proc and self.proc.poll() is not None:
            return "Reabrindo a captura…", "warn"
        if self.saving:
            return "Salvando…", "ok"
        if self.save_error:
            return self.save_error, "warn"
        hk = label(self.combo)
        if self.last_file and time.time() - self.last_at < 120:
            return f"Salvo às {datetime.fromtimestamp(self.last_at):%H:%M:%S} · {hk} salva de novo", "ok"
        return f"Pronto · {hk} salva os últimos {fmt_secs(self.secs)}", "ok"

    def live(self) -> dict | None:
        if not self.running:
            return None
        h = self.hub
        stale = not h or time.monotonic() - h.lv_at > 1.0
        lv = h.lv if h else {}
        return {"buf": 0.0 if stale else min(lv["buf"], float(self.secs)), "secs": self.secs,
                "pc": -120.0 if stale else lv["pc"],
                "mic": -120.0 if stale or not self._get("with_mic", True) else lv["mic"],
                "with_mic": bool(self._get("with_mic", True)), "saving": self.saving}

    def settings(self) -> list[dict]:
        from ...core import audio
        try:
            mics = audio.list_mics()
        except Exception:
            mics = []
        return [
            duration_field(self.secs, note="Fica na memória do PC: 1 min usa ~17 MB."),
            hotkey_field(self.combo),
            {"key": "mic_volume", "label": "Volume da sua voz", "type": "range", "value": self._get("mic_volume", 100),
             "min": 0, "max": 150, "step": 10, "unit": "%"},
            {"key": "mic", "label": "Microfone", "type": "select", "value": self._get("mic", "") or (mics[0] if mics else ""),
             "options": [{"value": m, "label": m} for m in mics] or [{"value": "", "label": "nenhum encontrado"}]},
            {"key": "with_mic", "label": "Incluir minha voz", "type": "bool", "value": bool(self._get("with_mic", True))},
            {"key": "beep", "label": "Bipe ao salvar", "type": "bool", "value": bool(self._get("beep", True))},
            {"key": "save_now", "label": "Salvar agora", "type": "button"},
            {"key": "open_folder", "label": "Abrir pasta dos replays", "type": "button"},
        ]

    def set_setting(self, key: str, value) -> None:
        if key == "secs":
            self.cfg["secs"] = parse_secs(value)
            if self.running:
                self._send_keep()
        elif key == "hotkey":
            _, self._hid = change_hotkey(self, value, self.save, self.combo, self._hid)
        elif key == "mic_volume":
            self.cfg["mic_volume"] = max(0, min(150, int(value)))
        elif key in ("with_mic", "beep"):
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
            paths.REPLAYS.mkdir(parents=True, exist_ok=True)
            os.startfile(paths.REPLAYS)
        else:
            raise KeyError(key)
