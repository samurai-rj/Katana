"""Replay de Áudio: guarda os últimos segundos do som do PC (e da sua voz) na memória; um atalho salva."""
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
from ...core.hotkeys import CHOICES, DEFAULT, hotkeys, label
from ...core.modules import Module

log = logging.getLogger("katana.replay")

DURATIONS = [15, 30, 60, 120]


class Replay(Module):
    id = "replay"
    name = "Replay de Áudio"
    desc = ("Aperte um atalho e salve os últimos segundos do som do PC (call, jogo, live), "
            "com ou sem a sua voz. Vira um MP3 pronto para mandar no Discord.")
    icon = "replay"
    hint = "Fica só na memória do PC: nada é gravado em arquivo até você apertar o atalho."

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self.proc: subprocess.Popen | None = None
        self._replies: queue.Queue = queue.Queue()
        self._cmd_lock = threading.Lock()
        self._lv = {"buf": 0.0, "pc": -120.0, "mic": -120.0}
        self._lv_at = 0.0
        self._hid: int | None = None
        self._stopping = False
        self._watch: threading.Thread | None = None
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

    # ------------------------------------------------------------ processo auxiliar
    def _spawn(self) -> None:
        cmd = [sys.executable, "--worker", "replay"] if paths.FROZEN else \
            [sys.executable, "-m", "katana", "--worker", "replay"]
        self.proc = subprocess.Popen(
            cmd, cwd=str(paths.ROOT), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", bufsize=1, creationflags=subprocess.CREATE_NO_WINDOW)
        self._replies = queue.Queue()
        threading.Thread(target=self._reader, args=(self.proc,), name="replay-reader", daemon=True).start()
        self._send_mic()

    def _reader(self, proc: subprocess.Popen) -> None:
        for line in proc.stdout:
            line = line.strip()
            if line.startswith("lv "):
                try:
                    b, p, m = (float(v) for v in line[3:].split())
                    self._lv = {"buf": b, "pc": p, "mic": m}
                    self._lv_at = time.monotonic()
                except ValueError:
                    pass
            elif line.startswith("log "):
                log.warning("replay: %s", line[4:])
            else:
                self._replies.put(line)

    def _cmd(self, text: str, timeout: float = 5.0) -> str:
        with self._cmd_lock:
            p = self.proc
            if not p or p.poll() is not None:
                raise RuntimeError("a captura não está rodando")
            while not self._replies.empty():
                self._replies.get_nowait()
            p.stdin.write(text + "\n")
            p.stdin.flush()
            try:
                return self._replies.get(timeout=timeout)
            except queue.Empty:
                raise RuntimeError("a captura não respondeu") from None

    def _send_mic(self) -> None:
        name = "-" if not self._get("with_mic", True) else self._get("mic", "")
        try:
            self._cmd(f"mic {name}")
        except Exception:
            log.debug("mic", exc_info=True)

    def _watchdog(self) -> None:
        """Se a captura cair, abre de novo (a memória recomeça do zero)."""
        while not self._stopping:
            time.sleep(2)
            if self._stopping:
                break
            if self.proc and self.proc.poll() is not None:
                log.warning("captura do replay caiu (código %s); reabrindo", self.proc.returncode)
                try:
                    self._spawn()
                except Exception:
                    log.exception("não consegui reabrir a captura")
                self.notify_changed()

    # ------------------------------------------------------------ ligar/desligar
    def start(self) -> None:
        self._stopping = False
        self._hid = self._register()   # primeiro: se não tiver atalho livre, nem abre a captura
        try:
            self._spawn()
        except Exception:
            hotkeys.unregister(self._hid)
            self._hid = None
            raise
        self._watch = threading.Thread(target=self._watchdog, name="replay-watch", daemon=True)
        self._watch.start()

    def stop(self) -> None:
        self._stopping = True
        if self._hid is not None:
            hotkeys.unregister(self._hid)
            self._hid = None
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                p.stdin.write("quit\n")
                p.stdin.flush()
                p.wait(2)
            except Exception:
                p.kill()
        self._lv = {"buf": 0.0, "pc": -120.0, "mic": -120.0}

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
        return f"Pronto · {hk} salva os últimos {self.secs} s", "ok"

    def live(self) -> dict | None:
        if not self.running:
            return None
        stale = time.monotonic() - self._lv_at > 1.0
        return {"buf": 0.0 if stale else self._lv["buf"], "secs": self.secs,
                "pc": -120.0 if stale else self._lv["pc"],
                "mic": -120.0 if stale or not self._get("with_mic", True) else self._lv["mic"],
                "with_mic": bool(self._get("with_mic", True)), "saving": self.saving}

    def settings(self) -> list[dict]:
        from ...core import audio
        try:
            mics = audio.list_mics()
        except Exception:
            mics = []
        return [
            {"key": "secs", "label": "Quanto tempo salvar", "type": "select", "value": str(self.secs),
             "options": [{"value": str(s), "label": f"Últimos {s} s" if s < 60 else f"Últimos {s // 60} min"}
                         for s in DURATIONS]},
            {"key": "hotkey", "label": "Atalho", "type": "select", "value": self.combo,
             "options": [{"value": k, "label": v} for k, v in CHOICES.items()]},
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
            v = int(value)
            if v not in DURATIONS:
                raise ValueError(value)
            self.cfg["secs"] = v
        elif key == "hotkey":
            if value not in CHOICES:
                raise ValueError(value)
            if self.running and value != self.combo:
                new = hotkeys.register(value, self.save)   # se falhar, levanta e mantém o antigo
                if self._hid is not None:
                    hotkeys.unregister(self._hid)
                self._hid = new
            self.cfg["hotkey"] = value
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
