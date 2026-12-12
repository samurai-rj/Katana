"""Áudio em tempo real: microfone → processamento → VB-Cable (+ "me ouvir" no fone).

    microfone físico ──► process() ──► CABLE Input   (Discord/jogo escutam "CABLE Output")
                                   └─► fone          (opcional, para você se ouvir)

O processamento roda no callback do microfone (blocos de 10 ms). As saídas leem de buffers
circulares que absorvem a pequena diferença de relógio entre os dispositivos.
Um vigia reabre tudo sozinho se um dispositivo sumir (fone desplugado, driver reiniciado).
"""
from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np
import sounddevice as sd

log = logging.getLogger("katana.audio")

SR = 48000
BLOCK = 480                        # 10 ms
CABLE_NAME = "CABLE Input"
NULL_OUT = os.environ.get("KATANA_NULL_OUT") == "1"   # testes: processa o mic mas não toca em nada


# ---------------------------------------------------------------- dispositivos
def _wasapi() -> int:
    for i, a in enumerate(sd.query_hostapis()):
        if "WASAPI" in a["name"]:
            return i
    raise RuntimeError("Áudio do Windows (WASAPI) indisponível")


def refresh_devices() -> None:
    """Relê a lista de dispositivos (o PortAudio guarda a lista da hora em que abriu)."""
    sd._terminate()
    sd._initialize()


def _is_virtual(name: str) -> bool:
    n = name.lower()
    return "cable" in n or "voicemeeter" in n


def list_mics() -> list[str]:
    """Microfones de verdade (sem cabos virtuais), na ordem do Windows."""
    api = _wasapi()
    out = []
    for d in sd.query_devices():
        if d["hostapi"] == api and d["max_input_channels"] > 0 and not _is_virtual(d["name"]):
            if d["name"] not in out:
                out.append(d["name"])
    return out


def default_mic() -> str | None:
    """O microfone padrão do Windows se for físico; senão o primeiro físico da lista."""
    api = _wasapi()
    idx = sd.query_hostapis(api)["default_input_device"]
    if idx >= 0:
        name = sd.query_devices(idx)["name"]
        if not _is_virtual(name):
            return name
    mics = list_mics()
    return mics[0] if mics else None


def _find(kind: str, name: str) -> int | None:
    api = _wasapi()
    key = "max_output_channels" if kind == "out" else "max_input_channels"
    cands = [i for i, d in enumerate(sd.query_devices())
             if d["hostapi"] == api and d[key] > 0 and name.lower() in d["name"].lower() and "16ch" not in d["name"]]
    return cands[0] if cands else None


def has_cable() -> bool:
    return _find("out", CABLE_NAME) is not None


def streamdeck_running() -> bool:
    """O StreamDeck-bySamurai também manda voz pro VB-Cable: os dois juntos = voz dobrada."""
    import psutil
    for p in psutil.process_iter(["name", "cmdline"]):
        try:
            if not (p.info["name"] or "").lower().startswith("python"):
                continue
            if "main.py" not in " ".join(p.info["cmdline"] or []):
                continue
            cwd = Path(p.cwd())
            if (cwd / "engine.py").exists() and (cwd.parent / "web" / "app.js").exists():
                return True
        except Exception:
            continue
    return False


# ---------------------------------------------------------------- buffer circular
class Ring:
    def __init__(self, size: int = SR) -> None:
        self.buf = np.zeros(size, np.float32)
        self.size, self.w, self.r = size, 0, 0
        self.lock = threading.Lock()

    def write(self, x: np.ndarray) -> None:
        with self.lock:
            n, end = len(x), self.w + len(x)
            if end <= self.size:
                self.buf[self.w:end] = x
            else:
                k = self.size - self.w
                self.buf[self.w:] = x[:k]
                self.buf[: n - k] = x[k:]
            self.w = end % self.size

    def read(self, n: int, target: int = BLOCK * 2, high: int = BLOCK * 8) -> np.ndarray:
        with self.lock:
            f = (self.w - self.r) % self.size
            if f > high:                       # acumulou atraso: volta para o alvo
                self.r = (self.w - target) % self.size
                f = target
            out = np.zeros(n, np.float32)
            m = min(n, f)
            if m:
                end = self.r + m
                if end <= self.size:
                    out[:m] = self.buf[self.r:end]
                else:
                    k = self.size - self.r
                    out[:k] = self.buf[self.r:]
                    out[k:m] = self.buf[: m - k]
                self.r = end % self.size
            return out


# ---------------------------------------------------------------- pipeline
class MicPipeline:
    def __init__(self, process: Callable[[np.ndarray], np.ndarray], mic: str, monitor: bool = False) -> None:
        self.process = process
        self.mic = mic
        self.monitor = monitor
        self.ok = False
        self.error = ""
        self.devices: dict[str, str] = {}
        self.blocks = 0                  # blocos processados (para testes/diagnóstico)
        self.slow_blocks = 0             # blocos que passaram de 8 ms
        self.zero_blocks = 0             # blocos seguidos de silêncio digital (mic no mudo do Windows)
        self._streams: dict[str, sd._StreamBase] = {}
        self._cable = Ring()
        self._mon = Ring()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------ controle
    def start(self, wait: float = 3.0) -> None:
        """Abre os dispositivos. Levanta RuntimeError com mensagem amigável se não der na 1ª vez."""
        self._open()
        self._stop.clear()
        self._thread = threading.Thread(target=self._watchdog, name="audio-watchdog", daemon=True)
        self._thread.start()

    @property
    def silent(self) -> bool:
        """Mais de 3 s de silêncio absoluto: o Windows está mandando zeros (mic no mudo/desativado)."""
        return self.zero_blocks > 300

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            self._close()

    def set_monitor(self, on: bool) -> None:
        self.monitor = on
        if NULL_OUT:
            return
        with self._lock:
            if on and "mon" not in self._streams and self.ok:
                self._open_monitor()
            elif not on and "mon" in self._streams:
                s = self._streams.pop("mon")
                try:
                    s.abort(); s.close()
                except Exception:
                    pass

    # ------------------------------------------------------------ streams
    def _open(self) -> None:
        with self._lock:
            self._close()
            refresh_devices()
            mic = _find("in", self.mic) if self.mic else None
            if mic is None:
                raise RuntimeError(f"Microfone não encontrado: {self.mic or '(nenhum)'}")
            if _is_virtual(sd.query_devices(mic)["name"]):
                raise RuntimeError("O microfone escolhido é um cabo virtual; escolha o microfone de verdade")
            ext = sd.WasapiSettings(auto_convert=True)
            self.devices = {"mic": sd.query_devices(mic)["name"]}
            self._cable, self._mon = Ring(), Ring()
            self._streams["mic"] = sd.InputStream(
                device=mic, samplerate=SR, channels=1, blocksize=BLOCK, dtype="float32",
                latency="low", extra_settings=ext, callback=self._on_mic)
            if not NULL_OUT:
                cable = _find("out", CABLE_NAME)
                if cable is None:
                    raise RuntimeError("VB-Cable não encontrado (falta o 'CABLE Input')")
                self.devices["cable"] = sd.query_devices(cable)["name"]
                self._streams["cable"] = sd.OutputStream(
                    device=cable, samplerate=SR, channels=2, blocksize=BLOCK, dtype="float32",
                    latency="low", extra_settings=ext, callback=self._on_cable)
                if self.monitor:
                    self._open_monitor()
            for s in self._streams.values():
                s.start()
            self.ok, self.error = True, ""
            log.info("áudio aberto: %s", self.devices)

    def _open_monitor(self) -> None:
        api = _wasapi()
        idx = sd.query_hostapis(api)["default_output_device"]
        if idx < 0 or _is_virtual(sd.query_devices(idx)["name"]):
            log.warning("sem fone padrão para o 'me ouvir'")
            return
        self.devices["mon"] = sd.query_devices(idx)["name"]
        s = sd.OutputStream(device=idx, samplerate=SR, channels=2, blocksize=BLOCK, dtype="float32",
                            latency="low", extra_settings=sd.WasapiSettings(auto_convert=True),
                            callback=self._on_mon)
        s.start()
        self._streams["mon"] = s

    def _close(self) -> None:
        for s in self._streams.values():
            try:
                s.abort(); s.close()
            except Exception:
                pass
        self._streams = {}
        self.ok = False

    def _watchdog(self) -> None:
        while not self._stop.wait(2.0):
            alive = self.ok and all(s.active for s in self._streams.values())
            if alive:
                continue
            try:
                self._open()
            except Exception as e:  # noqa: BLE001
                self.ok, self.error = False, str(e)
                log.warning("áudio caiu, tentando de novo: %s", e)
                with self._lock:
                    self._close()
                self._stop.wait(3.0)

    # ------------------------------------------------------------ callbacks (threads de áudio)
    def _on_mic(self, indata, frames, t, status) -> None:
        t0 = time.perf_counter()
        x = indata[:, 0]
        self.zero_blocks = self.zero_blocks + 1 if not x.any() else 0
        try:
            y = self.process(x.copy())
        except Exception:
            log.exception("erro no processamento; passando o som direto")
            y = x.copy()
        self.blocks += 1
        if time.perf_counter() - t0 > 0.008:
            self.slow_blocks += 1
        self._cable.write(y)
        if self.monitor:
            self._mon.write(y)

    def _on_cable(self, outdata, frames, t, status) -> None:
        v = self._cable.read(frames)
        outdata[:, 0] = v
        outdata[:, 1] = v

    def _on_mon(self, outdata, frames, t, status) -> None:
        v = self._mon.read(frames) * 0.8
        outdata[:, 0] = v
        outdata[:, 1] = v
