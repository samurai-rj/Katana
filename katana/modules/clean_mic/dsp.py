"""Cadeia do Microfone Limpo (mono, 48 kHz, blocos de 10 ms):

    corta-graves → supressão de ruído (RNNoise) → gate → EQ (3 bandas) → compressor → volume → limitador

Tudo em blocos com estado (nada "estala" entre um bloco e outro). Trocar preset/intensidade
no meio da fala só muda os parâmetros; os filtros mantêm a memória.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.signal import lfilter

from . import rnnoise

SR = 48000


# ---------------------------------------------------------------- filtros (receitas RBJ)
def _norm(b0, b1, b2, a0, a1, a2):
    return (np.array([b0, b1, b2]) / a0, np.array([1.0, a1 / a0, a2 / a0]))


def highpass(f0: float, q: float = 0.707):
    w = 2 * math.pi * f0 / SR
    al, c = math.sin(w) / (2 * q), math.cos(w)
    return _norm((1 + c) / 2, -(1 + c), (1 + c) / 2, 1 + al, -2 * c, 1 - al)


def peaking(f0: float, gain_db: float, q: float = 1.0):
    A, w = 10 ** (gain_db / 40), 2 * math.pi * f0 / SR
    al, c = math.sin(w) / (2 * q), math.cos(w)
    return _norm(1 + al * A, -2 * c, 1 - al * A, 1 + al / A, -2 * c, 1 - al / A)


def _shelf(f0: float, gain_db: float, high: bool, q: float = 0.707):
    A, w = 10 ** (gain_db / 40), 2 * math.pi * f0 / SR
    al, c, s = math.sin(w) / (2 * q), math.cos(w), 1 if high else -1
    sq = 2 * math.sqrt(A) * al
    b0 = A * ((A + 1) + s * (A - 1) * c + sq)
    b1 = -2 * s * A * ((A - 1) + s * (A + 1) * c)
    b2 = A * ((A + 1) + s * (A - 1) * c - sq)
    a0 = (A + 1) - s * (A - 1) * c + sq
    a1 = 2 * s * ((A - 1) - s * (A + 1) * c)
    a2 = (A + 1) - s * (A - 1) * c - sq
    return _norm(b0, b1, b2, a0, a1, a2)


def low_shelf(f0, gain_db):
    return _shelf(f0, gain_db, high=False)


def high_shelf(f0, gain_db):
    return _shelf(f0, gain_db, high=True)


class Biquad:
    """Filtro de 2ª ordem com memória entre blocos; coeficientes trocáveis ao vivo."""

    def __init__(self, ba) -> None:
        self.ba = ba
        self.zi = np.zeros(2)

    def set(self, ba) -> None:
        self.ba = ba  # troca atômica (tupla), a memória continua

    def __call__(self, x: np.ndarray) -> np.ndarray:
        b, a = self.ba
        y, self.zi = lfilter(b, a, x, zi=self.zi)
        return y.astype(np.float32)


# ---------------------------------------------------------------- presets
@dataclass(frozen=True)
class Preset:
    label: str
    hpf: float              # corta-graves (Hz)
    low: tuple              # (Hz, dB) low shelf
    presence: tuple         # (Hz, dB, Q) presença da voz
    air: tuple              # (Hz, dB) high shelf
    comp_thr: float         # dBFS
    comp_ratio: float
    gate_floor: float       # ganho com o gate fechado na intensidade máxima (0..1)
    gate_hold_ms: float
    denoise: float          # quanto do RNNoise usar na intensidade máxima (0..1)


PRESETS: dict[str, Preset] = {
    "natural": Preset("Natural", 80, (150, 0.0), (3000, 2.0, 1.0), (10000, 1.5), -24, 2.5, 0.30, 220, 1.00),
    "teclado": Preset("Teclado barulhento", 90, (150, 0.0), (3000, 2.0, 1.0), (10000, 1.0), -24, 3.0, 0.06, 160, 1.00),
    "ventilador": Preset("Ventilador / ar-condicionado", 120, (220, -3.0), (3000, 2.5, 1.0), (9000, 0.0), -24, 2.5, 0.15, 220, 1.00),
    "radio": Preset("Voz de rádio FM", 90, (130, 4.0), (3200, 3.0, 0.9), (11000, 3.0), -30, 4.0, 0.20, 220, 1.00),
}
DEFAULT_PRESET = "natural"


# ---------------------------------------------------------------- etapas dinâmicas
class Gate:
    """Abre com a voz, fecha no silêncio. Com RNNoise, quem decide é a probabilidade de voz
    (teclado e ventilador não abrem o gate); sem ele, um piso de ruído adaptativo."""

    def __init__(self) -> None:
        self.floor = 0.002
        self.open = False
        self.hold = 0
        self.g = 1.0
        self.closed = 0.3
        self.hold_n = int(SR * 0.22)

    def __call__(self, x: np.ndarray, vad: float | None) -> np.ndarray:
        n = len(x)
        r = float(np.sqrt(np.mean(x * x))) if n else 0.0
        if r < self.floor:
            self.floor = 0.8 * self.floor + 0.2 * max(r, 1e-5)
        else:
            self.floor *= 1.004
        if vad is None:   # sem RNNoise: só o piso de ruído adaptativo
            speech = r > max(self.floor * 3.5, 0.004)
        else:
            # o gate recebe o sinal já limpo pelo RNNoise. Medido: sobras de teclado/ventilador/chiado
            # ficam abaixo de -46 dBFS; fala passa de -40. Então: nível claro OU voz muito provável.
            speech = r > max(self.floor * 3.5, 0.0079) or (vad >= 0.85 and r > 0.001)
        if speech:
            self.open, self.hold = True, self.hold_n
        elif self.open:
            self.hold -= n
            if self.hold <= 0:
                self.open = False
        target = 1.0 if self.open else self.closed
        k = min(1.0, n / (SR * (0.004 if target > self.g else 0.09)))   # abre em ~4 ms, fecha em ~90 ms
        start = self.g
        self.g = start + (target - start) * k
        return x * np.linspace(start, self.g, n, dtype=np.float32)


class AutoGain:
    """Nivelador lento (AGC): enquanto você fala, puxa a voz para o mesmo volume médio.
    Só aprende com fala (gate aberto), então silêncio e ruído não sobem."""

    TARGET = -20.0     # dBFS RMS da fala
    MAX_UP, MAX_DOWN = 24.0, -12.0

    def __init__(self) -> None:
        self.g_db = 0.0

    def __call__(self, x: np.ndarray, speaking: bool) -> np.ndarray:
        n = len(x)
        start = self.g_db
        if speaking and n:
            lvl = 20 * math.log10(float(np.sqrt(np.mean(x * x))) + 1e-9)
            if lvl > -45:   # só aprende com nível de voz (sobras de ruído não sobem o ganho)
                want = min(self.MAX_UP, max(self.MAX_DOWN, self.TARGET - lvl))
                tau = 0.3 if want < self.g_db else 0.9      # baixa rápido, sobe mais devagar
                self.g_db = want + (self.g_db - want) * math.exp(-n / (SR * tau))
        g0, g1 = 10 ** (start / 20), 10 ** (self.g_db / 20)
        return x * np.linspace(g0, g1, n, dtype=np.float32)


class Compressor:
    """Deixa a voz no mesmo volume: segura os picos e (com o ganho de compensação) sobe o resto."""

    def __init__(self) -> None:
        self.thr, self.ratio, self.knee = -24.0, 2.5, 6.0
        self.gr = 0.0  # redução atual em dB (positivo)

    def set(self, thr: float, ratio: float) -> None:
        self.thr, self.ratio = thr, ratio

    def makeup_db(self) -> float:
        return -self.thr * (1 - 1 / self.ratio) * 0.2   # o grosso do volume quem ajusta é o AutoGain

    def __call__(self, x: np.ndarray) -> np.ndarray:
        n = len(x)
        r = float(np.sqrt(np.mean(x * x))) if n else 0.0
        lvl = 20 * math.log10(r + 1e-9)
        over = lvl - self.thr
        if over <= -self.knee / 2:
            want = 0.0
        elif over >= self.knee / 2:
            want = over * (1 - 1 / self.ratio)
        else:  # joelho suave
            want = (1 - 1 / self.ratio) * (over + self.knee / 2) ** 2 / (2 * self.knee)
        tau = 0.008 if want > self.gr else 0.15   # ataque 8 ms, soltura 150 ms
        a = math.exp(-n / (SR * tau))
        start = self.gr
        self.gr = want + (start - want) * a
        g0, g1 = 10 ** (-start / 20), 10 ** (-self.gr / 20)
        return x * np.linspace(g0, g1, n, dtype=np.float32)


class Limiter:
    """Teto de -1 dBFS: nunca deixa a voz estourar no Discord."""

    CEIL = 0.891

    def __init__(self) -> None:
        self.g = 1.0

    def __call__(self, x: np.ndarray) -> np.ndarray:
        n = len(x)
        peak = float(np.max(np.abs(x))) if n else 0.0
        need = min(1.0, self.CEIL / peak) if peak > 0 else 1.0
        if need < self.g:
            self.g = need                         # desce na hora (sem passar do teto)
            y = x * self.g
        else:
            start = self.g
            self.g = min(need, start + (1 - start) * (1 - math.exp(-n / (SR * 0.06))))  # volta em ~60 ms
            y = x * np.linspace(start, self.g, n, dtype=np.float32)
        np.clip(y, -0.99, 0.99, out=y)
        return y


def db(x: float) -> float:
    return 20 * math.log10(max(x, 1e-6))


# ---------------------------------------------------------------- cadeia completa
class Chain:
    def __init__(self, preset: str = DEFAULT_PRESET, intensity: float = 0.75, gain_db: float = 0.0,
                 use_rnnoise: bool = True) -> None:
        self.hpf = Biquad(highpass(80))
        self.low = Biquad(low_shelf(150, 0))
        self.pres = Biquad(peaking(3000, 0))
        self.air = Biquad(high_shelf(10000, 0))
        self.gate = Gate()
        self.agc = AutoGain()
        self.comp = Compressor()
        self.lim = Limiter()
        self.den = None
        if use_rnnoise:
            try:
                self.den = rnnoise.Denoiser()
            except RuntimeError:
                self.den = None
        self.bypass = False
        self.meters = {"in": -120.0, "out": -120.0, "gr": 0.0, "gate": False, "vad": 0.0}
        self.configure(preset, intensity, gain_db)

    @property
    def has_rnnoise(self) -> bool:
        return self.den is not None

    def configure(self, preset: str, intensity: float, gain_db: float) -> None:
        p = PRESETS.get(preset, PRESETS[DEFAULT_PRESET])
        i = min(1.0, max(0.0, float(intensity)))
        self.preset = preset if preset in PRESETS else DEFAULT_PRESET
        self.intensity = i
        self.hpf.set(highpass(p.hpf))
        self.low.set(low_shelf(*p.low))
        self.pres.set(peaking(*p.presence))
        self.air.set(high_shelf(*p.air))
        self.comp.set(p.comp_thr, p.comp_ratio)
        self.gate.closed = 1.0 - i * (1.0 - p.gate_floor)
        self.gate.hold_n = int(SR * p.gate_hold_ms / 1000)
        self.denoise_amt = p.denoise * min(1.0, i * 1.25)  # 80% de intensidade já usa o RNNoise todo
        self.out_gain = 10 ** ((self.comp.makeup_db() + float(gain_db)) / 20)

    def process(self, x: np.ndarray) -> np.ndarray:
        x = x.astype(np.float32, copy=False)
        self.meters["in"] = db(float(np.max(np.abs(x))) if len(x) else 0.0)
        if self.bypass:
            self.meters.update(out=self.meters["in"], gr=0.0, gate=True)
            return x
        y = self.hpf(x)
        vad = None
        if self.den is not None:
            clean = self.den.process(y)
            vad = self.den.vad
            a = self.denoise_amt
            y = clean if a >= 0.999 else clean * a + y * (1 - a)
        y = self.gate(y, vad)
        speaking = self.gate.open and self.gate.hold > self.gate.hold_n - len(y) * 3  # fala de verdade, não o rabo do gate
        y = self.agc(y, speaking)
        y = self.air(self.pres(self.low(y)))
        y = self.comp(y)
        y = y * self.out_gain
        y = self.lim(y)
        m = self.meters
        m["out"] = db(float(np.max(np.abs(y))) if len(y) else 0.0)
        m["gr"] = round(self.comp.gr, 1)
        m["gate"] = self.gate.open
        m["vad"] = round(vad, 2) if vad is not None else None
        return y
