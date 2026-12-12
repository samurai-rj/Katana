"""Bancada offline do Microfone Limpo: fala sintetizada (voz do Windows) + ruídos reais de PC.

Mede quanto ruído some nas pausas, se a fala é preservada, se o volume fica nivelado e o
custo de CPU por bloco. Grava antes/depois em WAV para ouvir.
Rode com:  .venv\\Scripts\\python.exe tests\\dsp_bench.py [pasta_saida]
"""
from __future__ import annotations

import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, lfilter, resample_poly

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from katana.modules.clean_mic import dsp  # noqa: E402

SR = 48000
BLOCK = 480
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="katana-dsp-"))
OUT.mkdir(parents=True, exist_ok=True)
rng = np.random.default_rng(7)


def tts(text: str) -> np.ndarray:
    """Fala com a voz do Windows (SAPI), devolvida em float32 48 kHz."""
    import win32com.client
    path = OUT / "_tts.wav"
    stream = win32com.client.Dispatch("SAPI.SpFileStream")
    fmt = win32com.client.Dispatch("SAPI.SpAudioFormat")
    fmt.Type = 39  # SAFT48kHz16BitMono
    stream.Format = fmt
    stream.Open(str(path), 3)
    voice = win32com.client.Dispatch("SAPI.SpVoice")
    for v in voice.GetVoices():
        if "pt" in v.GetAttribute("Language").lower() or "416" in v.GetAttribute("Language"):
            voice.Voice = v
            break
    voice.AudioOutputStream = stream
    voice.Speak(text)
    stream.Close()
    with wave.open(str(path)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        sr = w.getframerate()
    path.unlink(missing_ok=True)
    return x if sr == SR else resample_poly(x, SR, sr).astype(np.float32)


def save(name: str, x: np.ndarray) -> None:
    with wave.open(str(OUT / name), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x * x)) + 1e-9)


def fan(n):          # ruído rosado/grave constante, como ventilador ou ar-condicionado
    b, a = butter(2, 900 / (SR / 2), "low")
    return lfilter(b, a, rng.normal(0, 1, n)).astype(np.float32)


def keyboard(n):     # cliques curtos e agudos em ritmo de digitação
    x = np.zeros(n, np.float32)
    t = 0
    k = int(0.012 * SR)
    while True:
        t += int(rng.uniform(0.07, 0.22) * SR)
        if t + k >= n:
            break
        click = rng.normal(0, 1, k) * np.exp(-np.arange(k) / (0.002 * SR))
        b, a = butter(2, 1500 / (SR / 2), "high")
        x[t:t + k] += lfilter(b, a, click).astype(np.float32) * rng.uniform(0.6, 1.0)
    return x


def hiss(n):
    return rng.normal(0, 1, n).astype(np.float32)


def scaled(noise, target_db):
    return noise * (10 ** (target_db / 20) / (np.sqrt(np.mean(noise * noise)) + 1e-12))


def run(chain, x):
    out = np.zeros_like(x)
    times = []
    for i in range(0, len(x) - BLOCK + 1, BLOCK):
        t0 = time.perf_counter()
        out[i:i + BLOCK] = chain.process(x[i:i + BLOCK])
        times.append(time.perf_counter() - t0)
    return out, np.array(times)


def main() -> int:
    print("pasta:", OUT)
    speech = tts("Fala galera, beleza? Hoje a gente vai testar o microfone limpo do Katana. "
                 "Um, dois, três, testando.")
    speech = speech / np.max(np.abs(speech)) * 0.5
    gap = np.zeros(int(1.5 * SR), np.float32)
    # 1,5 s só de ruído, a fala, 1,5 s de ruído
    clean = np.concatenate([gap, speech, gap])
    n = len(clean)
    voiced = np.zeros(n, bool)
    voiced[len(gap):len(gap) + len(speech)] = np.abs(speech) > 0  # trecho da fala
    pause = ~voiced
    pause[:int(0.3 * SR)] = False  # ignora o começo (o gate ainda está aprendendo)

    ok = True
    print(f"RNNoise: {'sim' if dsp.Chain().has_rnnoise else 'NÃO (' + dsp.rnnoise.error() + ')'}\n")
    print(f"{'cenário':<22}{'ruído entra':>12}{'ruído sai':>11}{'fala entra':>12}{'fala sai':>10}{'ganho SNR':>11}{'pior bloco':>12}")
    for name, noise_fn, lvl in [("ventilador -38 dB", fan, -38), ("teclado -34 dB", keyboard, -34),
                                ("chiado -45 dB", hiss, -45)]:
        noise = scaled(noise_fn(n), lvl)
        x = clean + noise
        preset = {"ventilador -38 dB": "ventilador", "teclado -34 dB": "teclado"}.get(name, "natural")
        y, times = run(dsp.Chain(preset, 0.75), x)
        nin, nout = rms_db(x[pause]), rms_db(y[pause])
        sp_in, sp_out = rms_db(x[voiced]), rms_db(y[voiced])
        worst = times[10:].max() * 1000
        snr_gain = (sp_out - nout) - (sp_in - nin)   # quanto a fala "descolou" do ruído
        print(f"{name:<22}{nin:>9.1f} dB{nout:>8.1f} dB{sp_in:>9.1f} dB{sp_out:>7.1f} dB{snr_gain:>8.1f} dB{worst:>9.2f} ms")
        save(f"{preset}-antes.wav", x)
        save(f"{preset}-depois.wav", y)
        # chiado branco é o caso difícil com voz sintética (o RNNoise confia menos nela)
        ok &= snr_gain > (6 if preset == "natural" else 15) and sp_out > -30 and worst < 5

    # nivelamento: a mesma frase baixinha e alta deve sair parecida
    # (a frase é dita duas vezes e medimos a segunda: na vida real o nivelador já aprendeu seu volume)
    lv = []
    twice = np.concatenate([clean, clean])
    v2 = np.concatenate([np.zeros(n, bool), voiced])
    for g in (0.06, 0.6):
        y, _ = run(dsp.Chain("natural", 0.75), twice * g / 0.5 + scaled(hiss(2 * n), -60))
        lv.append(rms_db(y[v2]))
    spread_in = 20 * np.log10(0.6 / 0.06)
    print(f"\nnivelamento: entrada varia {spread_in:.0f} dB → saída varia {abs(lv[1] - lv[0]):.1f} dB")
    ok &= abs(lv[1] - lv[0]) < 8

    # o começo da fala não pode ser cortado pelo gate
    y, _ = run(dsp.Chain("teclado", 1.0), clean + scaled(hiss(n), -60))
    s = len(gap)
    onset = np.argmax(np.abs(speech) > 0.05)
    a = rms_db(y[s + onset: s + onset + int(0.05 * SR)])
    b = rms_db(y[s + onset + int(0.15 * SR): s + onset + int(0.4 * SR)])
    print(f"início da fala (primeiros 50 ms) vs. meio: {a - b:+.1f} dB (perto de 0 = não cortou)")
    ok &= a - b > -12

    # pico nunca passa do teto
    y, _ = run(dsp.Chain("radio", 1.0, gain_db=12), clean * 1.8)
    print(f"pico máximo com volume +12 dB e entrada estourada: {20 * np.log10(np.max(np.abs(y))):.2f} dBFS")
    ok &= np.max(np.abs(y)) <= 0.991

    print("\nRESULTADO:", "OK" if ok else "FALHOU")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
