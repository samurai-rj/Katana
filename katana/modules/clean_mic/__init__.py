"""Microfone Limpo: mic → corta-graves → RNNoise → gate → nivelador → EQ → compressor → limitador → VB-Cable."""
from __future__ import annotations

import logging

from ...core import audio
from ...core.modules import Module
from . import dsp, rnnoise

log = logging.getLogger("katana.clean_mic")


class CleanMic(Module):
    id = "clean_mic"
    name = "Microfone Limpo"
    desc = ("Tira o barulho de fundo e deixa a voz no mesmo volume, para o Discord e os jogos. "
            "Funciona com qualquer placa de vídeo.")
    icon = "mic"
    hint = "No Discord e no jogo, escolha “CABLE Output” como microfone."

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self.chain: dsp.Chain | None = None
        self.pipe: audio.MicPipeline | None = None
        self.bypass = False

    # ------------------------------------------------------------ configurações salvas
    def _get(self, key, default):
        return self.cfg.get(key, default)

    def _mic(self) -> str | None:
        want = self._get("mic", "")
        try:
            mics = audio.list_mics()
        except Exception:
            mics = []
        if want and want in mics:
            return want
        return audio.default_mic() if mics else None

    # ------------------------------------------------------------ ligar/desligar
    def start(self) -> None:
        if not audio.NULL_OUT:
            if not audio.has_cable():
                raise RuntimeError("VB-Cable não encontrado. Instale em vb-audio.com/Cable e reinicie o PC.")
            if audio.streamdeck_running():
                raise RuntimeError("O StreamDeck já está mandando sua voz pro VB-Cable. "
                                   "Feche o StreamDeck (ícone → Sair) para usar o Microfone Limpo.")
        mic = self._mic()
        if not mic:
            raise RuntimeError("Nenhum microfone encontrado. Conecte um e tente de novo.")
        self.chain = dsp.Chain(self._get("preset", dsp.DEFAULT_PRESET),
                               self._get("intensity", 75) / 100, self._get("gain", 0))
        self.chain.bypass = self.bypass
        if not self.chain.has_rnnoise:
            log.warning("sem RNNoise (%s): usando só gate/EQ/compressor", rnnoise.error())
        self.pipe = audio.MicPipeline(self.chain.process, mic, monitor=bool(self._get("monitor", False)))
        try:
            self.pipe.start()
        except Exception:
            self.pipe = None
            raise

    def stop(self) -> None:
        if self.pipe:
            self.pipe.stop()
        self.pipe = None
        if self.chain and self.chain.den:
            self.chain.den.close()
        self.chain = None

    def _restart(self) -> None:
        if self.running:
            self.stop()
            try:
                self.start()
            except Exception as e:  # noqa: BLE001
                self.running = False
                self.error = str(e)

    # ------------------------------------------------------------ estado
    def status(self):
        if self.error:
            return self.error, "error"
        if not self.running:
            return "Desligado", "off"
        p = self.pipe
        if p and not p.ok:
            return f"Reconectando… {p.error}".strip(), "warn"
        if p and p.silent:
            return "Microfone sem sinal: está no mudo do Windows?", "warn"
        extra = "" if self.chain and self.chain.has_rnnoise else " · sem RNNoise"
        mode = "comparando (efeito desligado)" if self.bypass else dsp.PRESETS[self.chain.preset].label
        return f"Ligado · {mode}{extra}", "ok"

    def live(self) -> dict | None:
        if not (self.running and self.chain):
            return None
        m = self.chain.meters
        return {"in": round(m["in"], 1), "out": round(m["out"], 1), "gr": m["gr"],
                "gate": bool(m["gate"]), "vad": m["vad"], "bypass": self.bypass,
                "silent": bool(self.pipe and self.pipe.silent)}

    def settings(self) -> list[dict]:
        try:
            mics = audio.list_mics()
        except Exception:
            mics = []
        mic = self._mic() or ""
        return [
            {"key": "preset", "label": "Ambiente", "type": "select", "value": self._get("preset", dsp.DEFAULT_PRESET),
             "options": [{"value": k, "label": p.label} for k, p in dsp.PRESETS.items()]},
            {"key": "intensity", "label": "Intensidade", "type": "range", "value": self._get("intensity", 75),
             "min": 0, "max": 100, "step": 5, "unit": "%"},
            {"key": "gain", "label": "Volume", "type": "range", "value": self._get("gain", 0),
             "min": -12, "max": 12, "step": 1, "unit": " dB"},
            {"key": "mic", "label": "Microfone", "type": "select", "value": mic,
             "options": [{"value": m, "label": m} for m in mics] or [{"value": "", "label": "nenhum encontrado"}]},
            {"key": "monitor", "label": "Me ouvir no fone", "type": "bool", "value": bool(self._get("monitor", False))},
            {"key": "bypass", "label": "Comparar (desliga o efeito)", "type": "bool", "value": self.bypass},
        ]

    def set_setting(self, key: str, value) -> None:
        if key == "preset":
            if value not in dsp.PRESETS:
                raise ValueError(value)
            self.cfg["preset"] = value
        elif key == "intensity":
            self.cfg["intensity"] = max(0, min(100, int(value)))
        elif key == "gain":
            self.cfg["gain"] = max(-12, min(12, int(value)))
        elif key == "monitor":
            self.cfg["monitor"] = bool(value)
            if self.pipe:
                self.pipe.set_monitor(bool(value))
            return
        elif key == "bypass":
            self.bypass = bool(value)       # de propósito não fica salvo: sempre volta ligado
            if self.chain:
                self.chain.bypass = self.bypass
            return
        elif key == "mic":
            self.cfg["mic"] = str(value)
            self._restart()
            return
        else:
            raise KeyError(key)
        if self.chain:
            self.chain.configure(self.cfg.get("preset", dsp.DEFAULT_PRESET),
                                 self.cfg.get("intensity", 75) / 100, self.cfg.get("gain", 0))
