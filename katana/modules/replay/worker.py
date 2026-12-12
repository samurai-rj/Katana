"""Processo separado do Replay: guarda na MEMÓRIA os últimos ~2 min do som do PC (loopback) e do mic.

Nada vai para o disco até o Katana pedir um "dump". Fica em outro processo porque a captura de
loopback usa COM do seu jeito; se der problema, só este processo cai e o Katana o reabre.

Protocolo (uma linha por comando, pelo stdin):
    mic <nome>|-              escolhe o microfone ('-' = sem microfone)
    dump <segs> <mic 0|1> <ganho_mic> <caminho>   ->  ok <segs_reais> | err <motivo>
    tracks <t0> <t1> <ganho_mic> <wav_pc>|<wav_mic ou ->   (Clipes: faixas separadas, por horário)
    quit
O worker também manda sozinho, ~10x/s:  lv <segs_na_memória> <db_pc> <db_mic>
Sai sozinho quando o stdin fecha (o Katana fechou).

KATANA_REPLAY_FAKE=1: não captura nada, gera bipes sintéticos (para testes sem áudio de verdade).
"""
from __future__ import annotations

import os
import sys
import threading
import time
import warnings

import numpy as np

SR = 48000
SECS = 122
CHUNK = 2400                     # 50 ms
FAKE = os.environ.get("KATANA_REPLAY_FAKE") in ("1", "sync")
# "sync": em vez de bipes soltos, um clique curto em cada segundo cheio do relógio (som do PC) e em cada
# meio segundo (mic) — o teste de sincronia confere se o clique cai junto do flash no vídeo.
FAKE_SYNC = os.environ.get("KATANA_REPLAY_FAKE") == "sync"
LAT = float(os.environ.get("KATANA_AUDIO_LAT", "0"))   # atraso da placa de som (s), medido no teste real


class Ring:
    def __init__(self, ch: int) -> None:
        self.buf = np.zeros((SR * SECS, ch), np.int16)
        self.w = 0
        self.filled = 0
        self.last = time.monotonic()
        self.db = -120.0
        self.lock = threading.Lock()

    def put(self, x: np.ndarray) -> None:
        if len(x):
            self.db = 20 * np.log10(float(np.sqrt(np.mean(x * x))) + 1e-9)
        x = np.clip(x * 32767, -32768, 32767).astype(np.int16)
        with self.lock:
            n = len(x)
            if n >= len(self.buf):
                x, n = x[-len(self.buf):], len(self.buf)
            end = self.w + n
            if end <= len(self.buf):
                self.buf[self.w:end] = x
            else:
                k = len(self.buf) - self.w
                self.buf[self.w:] = x[:k]
                self.buf[: n - k] = x[k:]
            self.w = end % len(self.buf)
            self.filled = min(len(self.buf), self.filled + n)
            self.last = time.monotonic()

    def fill_gap(self) -> None:
        """Sem nada tocando, o Windows não manda dados: completa o buraco com silêncio."""
        gap = time.monotonic() - self.last
        if gap > 0.15:
            self.put(np.zeros((int(gap * SR), self.buf.shape[1]), np.float32))
            self.db = -120.0

    def last_n(self, n: int) -> np.ndarray:
        with self.lock:
            n = min(n, self.filled)
            idx = (self.w - n + np.arange(n)) % len(self.buf)
            return self.buf[idx].astype(np.float32) / 32768

    def span(self, t0: float, t1: float) -> np.ndarray:
        """Som entre os instantes t0 e t1 (relógio time.monotonic). O que não está na memória vira silêncio.
        A última amostra guardada é de self.last (menos a latência da placa de som, LAT)."""
        n = max(0, int(round((t1 - t0) * SR)))
        out = np.zeros((n, self.buf.shape[1]), np.float32)
        with self.lock:
            end_t = self.last - LAT
            # posição (em amostras, contando para trás a partir da última) de t0 e t1
            # amostra j (j=1 é a última) é do instante end_t - (j-1)/SR
            j0 = int(round((end_t - t0) * SR)) + 1
            idx_back = j0 - np.arange(n)          # <=0: depois da última (ainda não chegou)
            ok = (idx_back > 0) & (idx_back <= self.filled)
            if ok.any():
                pos = (self.w - idx_back[ok]) % len(self.buf)
                out[ok] = self.buf[pos].astype(np.float32) / 32768
        return out


pc = Ring(2)
mic = Ring(1)
mic_name = {"v": None}          # None = sem mic; "" = padrão
mic_gen = {"v": 0}              # muda quando o mic é trocado: a thread do mic reabre


def _sc():
    warnings.filterwarnings("ignore")   # 'data discontinuity' do soundcard
    import soundcard as sc
    return sc


def _fake_clicks(ring: Ring, ch: int, phase: float, freq: float) -> None:
    """Gera exatamente o som 'de agora': amostra i corresponde ao instante time.time() real dela,
    com um clique de 30 ms quando o relógio passa de um segundo cheio (+ phase)."""
    off = time.time() - time.monotonic()
    t_mono = time.monotonic()
    while True:
        time.sleep(0.02)
        now = time.monotonic()
        n = int((now - t_mono) * SR)
        if n <= 0:
            continue
        ts = off + t_mono + np.arange(1, n + 1) / SR          # instante de cada amostra (relógio real)
        frac = (ts - phase) % 1.0
        x = np.where(frac < 0.03, 0.5 * np.sin(2 * np.pi * freq * ts), 0.0).astype(np.float32)
        t_mono += n / SR
        ring.put(np.repeat(x[:, None], ch, axis=1))
        ring.last = t_mono                                     # a última amostra é exatamente deste instante


def capture_pc() -> None:
    if FAKE_SYNC:
        _fake_clicks(pc, 2, 0.0, 1000)
    if FAKE:
        t = 0
        while True:
            k = np.arange(t, t + CHUNK)
            tone = (0.2 * np.sin(2 * np.pi * 440 * k / SR) * ((k // (SR // 2)) % 2)).astype(np.float32)
            pc.put(np.column_stack([tone, tone]))
            t += CHUNK
            time.sleep(CHUNK / SR)
    sc = _sc()
    while True:
        try:
            spk = sc.default_speaker()
            lb = sc.get_microphone(spk.id, include_loopback=True)
            with lb.recorder(samplerate=SR, channels=2, blocksize=960) as rec:
                checked = time.monotonic()
                while True:
                    t0 = time.monotonic()
                    x = rec.record(numframes=CHUNK)
                    took = time.monotonic() - t0
                    if took > CHUNK / SR + 0.25:      # ficou parado no silêncio: põe o silêncio antes
                        pc.put(np.zeros((int((took - CHUNK / SR) * SR), 2), np.float32))
                    if len(x):
                        pc.put(x[:, :2] if x.shape[1] >= 2 else np.repeat(x, 2, axis=1))
                    if time.monotonic() - checked > 3:   # trocou o fone/caixa padrão? reabre
                        checked = time.monotonic()
                        if sc.default_speaker().id != spk.id:
                            break
        except Exception as e:  # noqa: BLE001
            print(f"log captura do PC: {e}", flush=True)
            time.sleep(2)


def _find_mic(sc, name: str):
    mics = [m for m in sc.all_microphones() if not getattr(m, "isloopback", False)
            and "cable" not in m.name.lower()]
    if name:
        for m in mics:
            if m.name == name or name.lower() in m.name.lower():
                return m
    d = sc.default_microphone()
    if "cable" not in d.name.lower():
        return d
    return mics[0] if mics else None


def capture_mic() -> None:
    if FAKE_SYNC:
        while mic_name["v"] is None:
            time.sleep(0.1)
        _fake_clicks(mic, 1, 0.5, 500)
    if FAKE:
        t = 0
        while True:
            if mic_name["v"] is None:
                time.sleep(0.2)
                continue
            k = np.arange(t, t + CHUNK)
            mic.put((0.1 * np.sin(2 * np.pi * 220 * k / SR)).astype(np.float32)[:, None])
            t += CHUNK
            time.sleep(CHUNK / SR)
    sc = _sc()
    while True:
        gen, name = mic_gen["v"], mic_name["v"]
        if name is None:
            time.sleep(0.3)
            continue
        try:
            dev = _find_mic(sc, name)
            if dev is None:
                time.sleep(2)
                continue
            with dev.recorder(samplerate=SR, channels=1, blocksize=960) as rec:
                while mic_gen["v"] == gen:
                    x = rec.record(numframes=CHUNK)
                    mic.put(x[:, :1])
        except Exception as e:  # noqa: BLE001
            print(f"log captura do mic: {e}", flush=True)
            time.sleep(2)


def dump(secs: float, with_mic: bool, mic_gain: float, path: str) -> float:
    import soundfile as sf
    pc.fill_gap()
    n = int(secs * SR)
    a = pc.last_n(n)
    if with_mic and mic_name["v"] is not None and mic.filled:
        m = mic.last_n(len(a))
        if len(m) < len(a):
            m = np.vstack([np.zeros((len(a) - len(m), 1), np.float32), m])
        a = a + m * mic_gain
    peak = float(np.max(np.abs(a))) if len(a) else 0.0
    if peak > 0.98:                    # sem estourar: abaixa o trecho todo em vez de cortar o pico
        a *= 0.98 / peak
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    if path.lower().endswith(".mp3"):
        sf.write(tmp, a, SR, format="MP3", subtype="MPEG_LAYER_III")
    else:
        sf.write(tmp, a, SR, format="WAV", subtype="PCM_16")
    os.replace(tmp, path)
    return len(a) / SR


def tracks(t0: float, t1: float, mic_gain: float, pc_path: str, mic_path: str) -> float:
    """Para os Clipes: som do PC e mic em arquivos SEPARADOS, do instante t0 ao t1 (relógio time.time())."""
    import soundfile as sf
    pc.fill_gap()
    off = time.time() - time.monotonic()
    a = pc.span(t0 - off, t1 - off)
    sf.write(pc_path, a, SR, format="WAV", subtype="PCM_16")
    if mic_path != "-":
        m = mic.span(t0 - off, t1 - off) * mic_gain if mic_name["v"] is not None else np.zeros((len(a), 1), np.float32)
        sf.write(mic_path, np.clip(m, -1, 1), SR, format="WAV", subtype="PCM_16")
    return len(a) / SR


def levels() -> None:
    while True:
        time.sleep(0.1)
        if time.monotonic() - pc.last > 0.3:
            pc.db = -120.0
        print(f"lv {pc.filled / SR:.1f} {pc.db:.1f} {mic.db if mic_name['v'] is not None else -120.0:.1f}", flush=True)


def main() -> None:
    for fn in (capture_pc, capture_mic, levels):
        threading.Thread(target=fn, daemon=True).start()
    for line in sys.stdin:
        parts = line.strip().split(" ", 4)
        try:
            if parts[0] == "mic":
                arg = line.strip()[4:]
                mic_name["v"] = None if arg == "-" else arg
                mic_gen["v"] += 1
                mic.filled, mic.db = 0, -120.0
                print("ok", flush=True)
            elif parts[0] == "dump":
                got = dump(float(parts[1]), parts[2] == "1", float(parts[3]), parts[4])
                print(f"ok {got:.2f}", flush=True)
            elif parts[0] == "tracks":
                # tracks <t0> <t1> <ganho_mic> <caminho_pc>|<caminho_mic ou ->
                _, t0, t1, gain, rest = line.strip().split(" ", 4)
                pc_path, mic_path = rest.split("|", 1)
                got = tracks(float(t0), float(t1), float(gain), pc_path, mic_path)
                print(f"ok {got:.3f}", flush=True)
            elif parts[0] == "quit":
                break
        except Exception as e:  # noqa: BLE001
            print(f"err {e}", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
