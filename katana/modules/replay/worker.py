"""Processo separado do Replay: guarda na MEMÓRIA os últimos ~2 min do som do PC (loopback) e do mic.

Nada vai para o disco até o Katana pedir um "dump". Fica em outro processo porque a captura de
loopback usa COM do seu jeito; se der problema, só este processo cai e o Katana o reabre.

Protocolo (uma linha por comando, pelo stdin):
    mic <nome>|-              escolhe o microfone ('-' = sem microfone)
    keep <segs>               quanto tempo guardar na memória (o que já estava guardado continua)
    dump <segs> <mic 0|1> <ganho_mic> <caminho>   ->  ok <segs_reais> | err <motivo>
    games 1|0                 Clipes: liga/desliga a separação do som do jogo e do Discord (captura por programa)
    tracks <t0> <t1> <ganho_mic> <pasta> <mic 0|1>   (Clipes: faixas separadas, por horário)
        -> ok <dur> <dB_jogo> <dB_outros> <dB_mic> <tem_jogo 0|1> <dB_discord> <tem_discord 0|1>
        grava na pasta mix.wav, game.wav, other.wav, discord.wav, mic.wav
O worker avisa também:  discord on | discord off  (Clipes: Discord aberto e separado)
O worker avisa também:  discord on | discord off  (Clipes: Discord aberto e separado)
    quit
O worker também manda sozinho, ~10x/s:  lv <segs_na_memória> <db_pc> <db_mic>
e, quando o jogo muda:  game <nome.exe> | game -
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
SECS = 122                       # quanto guardar até o Katana mandar "keep"
MAX_SECS = 1260                  # teto (21 min): 20 min de clipe + folga
CHUNK = 2400                     # 50 ms
FAKE = os.environ.get("KATANA_REPLAY_FAKE") in ("1", "sync")
# "sync": em vez de bipes soltos, um clique curto em cada segundo cheio do relógio (som do PC) e em cada
# meio segundo (mic) — o teste de sincronia confere se o clique cai junto do flash no vídeo.
FAKE_SYNC = os.environ.get("KATANA_REPLAY_FAKE") == "sync"
LAT = float(os.environ.get("KATANA_AUDIO_LAT", "0"))   # atraso da placa de som (s), medido no teste real


class Ring:
    def __init__(self, ch: int, secs: float = SECS) -> None:
        self.buf = np.zeros((max(1, int(SR * secs)), ch), np.int16)
        self.w = 0
        self.filled = 0
        self.last = time.monotonic()
        self.db = -120.0
        self.lock = threading.Lock()

    def put(self, x: np.ndarray, t_end: float | None = None) -> None:
        """t_end: instante (time.monotonic) da última amostra, quando o Windows informa; senão 'agora'.
        Com t_end, se faltou um pedaço (o Windows perdeu ou atrasou), o buraco vira silêncio no lugar certo
        em vez de "encolher" o tempo (o que deixaria o som adiantado em relação ao vídeo)."""
        if t_end is not None and self.filled:
            gap = (t_end - len(x) / SR) - self.last
            if 0.004 < gap < 5:
                self.put(np.zeros((int(round(gap * SR)), self.buf.shape[1]), np.float32), t_end - len(x) / SR)
                self.db = -120.0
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
            self.last = time.monotonic() if t_end is None else t_end

    def resize(self, secs: float) -> None:
        """Muda quanto o anel guarda, mantendo o som mais recente que couber."""
        n = max(1, int(SR * secs))
        with self.lock:
            if n == len(self.buf):
                return
            k = min(self.filled, n)
            idx = (self.w - k + np.arange(k)) % len(self.buf)
            nb = np.zeros((n, self.buf.shape[1]), np.int16)
            nb[:k] = self.buf[idx]
            self.buf, self.w, self.filled = nb, k % n, k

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
game = Ring(2, 1)               # só o som do jogo (captura por programa); cresce com "games 1"
keep_secs = {"v": SECS}


class MixRing:
    """Anel indexado pelo HORÁRIO (não pela ordem de chegada): vários programas escrevem e o som é SOMADO no
    instante certo de cada um. É o "Outros sons" quando o Discord está separado: cada programa que toca som
    (música, navegador...) tem a sua captura, e todas caem aqui."""

    def __init__(self, secs: float = 1) -> None:
        self.n = max(SR, int(SR * secs))
        self.buf = np.zeros((self.n, 2), np.int16)   # 16 bits como os outros anéis: metade da memória
        self.head = 0                 # índice absoluto (amostras desde o início do relógio) já preparado
        self.lock = threading.Lock()

    def resize(self, secs: float) -> None:
        """Muda o tamanho MANTENDO o som mais recente (antes zerava: ao começar a gravação longa, ou trocar o
        tempo do clipe, o 'Outros sons' perdia o que já estava guardado)."""
        n = max(SR, int(SR * secs))
        with self.lock:
            if n == self.n:
                return
            k = min(self.n, n, self.head)
            nb = np.zeros((n, 2), np.int16)
            if k:
                j = np.arange(self.head - k, self.head)
                nb[j % n] = self.buf[j % self.n]
            self.n, self.buf = n, nb

    def _prepare(self, end: int) -> None:
        """Zera as posições entre o que já estava preparado e 'end' (o anel dá a volta por cima do antigo)."""
        if end <= self.head:
            return
        start = max(self.head, end - self.n)
        for a in range(start, end, self.n):
            b = min(end, a + self.n)
            i0, i1 = a % self.n, (b - 1) % self.n + 1
            if i0 < i1:
                self.buf[i0:i1] = 0
            else:
                self.buf[i0:] = 0
                self.buf[:i1] = 0
        self.head = end

    def add(self, x: np.ndarray, t_end: float) -> None:
        end = int(round(t_end * SR))          # horário "cru" da captura (a leitura desconta LAT)
        start = end - len(x)
        with self.lock:
            self._prepare(end)
            lo = max(start, self.head - self.n)
            if lo >= end:
                return
            x = x[lo - start:]
            idx = np.arange(lo, end) % self.n
            acc = self.buf[idx].astype(np.int32) + np.round(np.clip(x, -1, 1) * 32767).astype(np.int32)
            self.buf[idx] = np.clip(acc, -32768, 32767)

    def span(self, t0: float, t1: float) -> np.ndarray:
        a = int(round(t0 * SR))
        n = max(0, int(round((t1 - t0) * SR)))
        out = np.zeros((n, 2), np.float32)
        with self.lock:
            j = a + np.arange(n)
            ok = (j < self.head) & (j >= self.head - self.n)
            if ok.any():
                out[ok] = self.buf[j[ok] % self.n] / 32768.0
        return out


discord = Ring(2, 1)            # só o Discord (call), quando ele estiver aberto
others = MixRing(1)             # tudo menos jogo e Discord, somado programa por programa
discord_spans: list[list] = []  # quando "discord" valia
sep_spans: list[list] = []      # quando "others" (outros programas, um a um) valia


def set_keep(secs: float) -> None:
    secs = max(5.0, min(MAX_SECS, secs))
    keep_secs["v"] = secs
    for r in (pc, mic) + ((game, discord, others) if games_on["v"] else ()):
        r.resize(secs)
games_on = {"v": False}
game_state = {"name": "", "pid": 0}
game_spans: list[list] = []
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


_K = 0.7071


def to_stereo(x: np.ndarray) -> np.ndarray:
    """Som surround (5.1/7.1) para estéreo, como um fone estéreo tocaria. Ordem padrão do Windows:
    FL FR FC LFE BL BR SL SR (5.1: FL FR FC LFE SL SR). Só pegar os 2 primeiros perde o centro
    (vozes, muita coisa do jogo) e os lados/fundo."""
    n = x.shape[1]
    if n == 1:
        return np.repeat(x, 2, axis=1)
    if n < 6:
        return x[:, :2]
    l, r, c, lfe = x[:, 0], x[:, 1], x[:, 2], x[:, 3]
    left = l + _K * c + 0.5 * lfe
    right = r + _K * c + 0.5 * lfe
    for i in range(4, min(n, 8), 2):          # pares traseiro/lateral: esquerda, direita
        left = left + _K * x[:, i]
        right = right + _K * x[:, i + 1]
    out = np.column_stack([left, right]).astype(np.float32)
    peak = float(np.max(np.abs(out))) if len(out) else 0.0
    if peak > 1.0:                             # somar canais pode passar do máximo: abaixa só esse trecho
        out /= peak
    return out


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
    try:
        _endpoint_loop(pc, loopback=True)          # o jeito certo: horário de cada pacote vem do Windows
    except Exception as e:  # noqa: BLE001
        print(f"log captura do PC com horário do Windows indisponível ({e}); usando a comum", flush=True)
    sc = _sc()
    while True:
        try:
            spk = sc.default_speaker()
            lb = sc.get_microphone(spk.id, include_loopback=True)
            nch = max(2, int(getattr(lb, "channels", 2) or 2))   # fone 7.1 (ex.: Xear) = 8 canais
            with lb.recorder(samplerate=SR, channels=nch, blocksize=960) as rec:
                checked = time.monotonic()
                while True:
                    t0 = time.monotonic()
                    x = rec.record(numframes=CHUNK)
                    took = time.monotonic() - t0
                    if took > CHUNK / SR + 0.25:      # ficou parado no silêncio: põe o silêncio antes
                        pc.put(np.zeros((int((took - CHUNK / SR) * SR), 2), np.float32))
                    if len(x):
                        pc.put(to_stereo(x))
                    if time.monotonic() - checked > 3:   # trocou o fone/caixa padrão? reabre
                        checked = time.monotonic()
                        if sc.default_speaker().id != spk.id:
                            break
        except Exception as e:  # noqa: BLE001
            print(f"log captura do PC: {e}", flush=True)
            time.sleep(2)


def _endpoint_loop(ring: "Ring", loopback: bool) -> None:
    """Lê um dispositivo inteiro (saída padrão em loopback, ou o microfone escolhido) com o horário do Windows.
    Reabre se o dispositivo padrão mudar ou o mic for trocado. Só sai (com exceção) se nem abrir da 1ª vez."""
    from ...core import procloop as pl
    import comtypes
    comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    first = True
    while True:
        gen, name = mic_gen["v"], mic_name["v"]
        if not loopback and name is None:
            time.sleep(0.3)
            continue
        try:
            cap = pl.EndpointCapture(loopback, "" if loopback else name)
        except Exception:
            if first:
                raise
            time.sleep(2)
            continue
        first = False
        try:
            checked = time.monotonic()
            while True:
                x, t_end = cap.read(100)
                if x is not None:
                    ring.put(to_stereo(x) if loopback else x.mean(axis=1, keepdims=True), t_end)
                    time.sleep(BATCH)
                elif loopback and time.monotonic() - ring.last > 0.3:
                    ring.fill_gap()                        # nada tocando: o Windows não manda nada
                if not loopback and mic_gen["v"] != gen:
                    break
                if time.monotonic() - checked > 3:
                    checked = time.monotonic()
                    if loopback and pl.EndpointCapture.default_id(True) != cap.dev_id:
                        break                              # trocou o fone/caixa padrão
        except Exception as e:  # noqa: BLE001
            print(f"log captura {'do PC' if loopback else 'do mic'}: {e}", flush=True)
            time.sleep(1)
        finally:
            cap.close()


BATCH = 0.04       # leitores dormem 40 ms entre leituras: pegam ~4 pacotes de 10 ms por vez (menos CPU)
# ...mas SÓ na captura do dispositivo inteiro (PC e mic), que guarda 200 ms. A captura por PROGRAMA (jogo, Discord,
# "outros") guarda só ~30 ms, seja qual for o pedido: dormir 40 ms ali fazia o Windows descartar 1 pacote de 10 ms
# a cada leitura, sem avisar (25% do som sumia e virava "cortes"). Lá a leitura acompanha cada pacote.


def _proc_reader(cap, ring: Ring, stop: threading.Event) -> None:
    import comtypes
    comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    try:
        while not stop.is_set():
            x, t_end = cap.read(100)
            if x is not None:
                ring.put(x, t_end)            # sem pausa aqui: ver BATCH
            elif time.monotonic() - ring.last > 0.3:
                ring.fill_gap()
    except Exception as e:  # noqa: BLE001
        print(f"log captura por programa: {e}", flush=True)
    finally:
        cap.close()
        stop.set()


def _fake_game(stop: threading.Event) -> None:
    game_state.update(name="JogoDeTeste.exe", pid=-1)
    print("game JogoDeTeste.exe", flush=True)
    game_spans.append([time.monotonic(), None])
    off = time.time() - time.monotonic()
    t_mono = time.monotonic()
    while not stop.is_set():                  # clique em cada segundo cheio + 0,25 s, 1500 Hz
        time.sleep(0.02)
        now = time.monotonic()
        n = int((now - t_mono) * SR)
        if n <= 0:
            continue
        ts = off + t_mono + np.arange(1, n + 1) / SR
        x = np.where((ts - 0.25) % 1.0 < 0.03, 0.02 * np.sin(2 * np.pi * 1500 * ts), 0.0).astype(np.float32)
        t_mono += n / SR
        game.put(np.repeat(x[:, None], 2, axis=1), t_mono)
    game_spans[-1][1] = time.monotonic()


def watch_games() -> None:
    """Acha o jogo (janela em tela cheia) e grava o som dele à parte (o resto: watch_apps).
    Continua com o mesmo jogo mesmo se a pessoa der Alt+Tab; só troca se OUTRO jogo ficar em tela cheia."""
    try:
        from ...core import procloop as pl
    except Exception as e:  # noqa: BLE001
        print(f"log captura por programa indisponível: {e}", flush=True)
        return
    stop: threading.Event | None = None
    while True:
        time.sleep(1.0)
        try:
            if FAKE_SYNC:
                if games_on["v"] and stop is None:
                    stop = threading.Event()
                    threading.Thread(target=_fake_game, args=(stop,), daemon=True).start()
                elif not games_on["v"] and stop is not None:
                    stop.set()
                    stop = None
                    game_state.update(name="", pid=0)
                continue
            if FAKE:
                continue
            cur = game_state["pid"]
            fg = pl.foreground_game() if games_on["v"] else None
            ended = stop is not None and (stop.is_set() or not pl.alive(cur) or not games_on["v"])
            switch = fg is not None and fg[0] != cur
            if stop is not None and (ended or switch):
                stop.set()
                stop = None
                now = time.monotonic()
                if game_spans and game_spans[-1][1] is None:
                    game_spans[-1][1] = now
                game_state.update(name="", pid=0)
                print("game -", flush=True)
            if stop is None and fg is not None:
                pid, name = fg
                try:
                    g = pl.ProcessCapture(pid, pl.INCLUDE)
                except Exception as e:  # noqa: BLE001
                    print(f"log não deu para separar o som de {name}: {e}", flush=True)
                    continue
                stop = threading.Event()
                with game.lock:                      # começa limpo: nada de som "velho" no horário errado
                    game.filled, game.w = 0, 0
                game.last = time.monotonic()
                game_spans.append([time.monotonic(), None])
                del game_spans[:-20]
                threading.Thread(target=_proc_reader, args=(g, game, stop), daemon=True).start()
                game_state.update(name=name, pid=pid)
                print(f"game {name}", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"log vigia de jogos: {e}", flush=True)


def _fake_discord(stop: threading.Event) -> None:
    """Teste: Discord = clique em cada segundo cheio + 0,75 s (2500 Hz); 'outros' = o mesmo som do PC de teste."""
    discord_spans.append([time.monotonic(), None])
    off = time.time() - time.monotonic()
    t_mono = time.monotonic()
    while not stop.is_set():
        time.sleep(0.02)
        now = time.monotonic()
        n = int((now - t_mono) * SR)
        if n <= 0:
            continue
        ts = off + t_mono + np.arange(1, n + 1) / SR
        d = np.where((ts - 0.75) % 1.0 < 0.03, 0.3 * np.sin(2 * np.pi * 2500 * ts), 0.0).astype(np.float32)
        o = np.where(ts % 1.0 < 0.03, 0.5 * np.sin(2 * np.pi * 1000 * ts), 0.0).astype(np.float32)
        t_mono += n / SR
        discord.put(np.repeat(d[:, None], 2, axis=1), t_mono)
        others.add(np.repeat(o[:, None], 2, axis=1), t_mono)
    discord_spans[-1][1] = time.monotonic()


def _mix_reader(cap, stop: threading.Event) -> None:
    import comtypes
    comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    try:
        while not stop.is_set():
            x, t_end = cap.read(100)
            if x is not None:
                others.add(x, t_end)          # sem pausa aqui: ver BATCH
    except Exception:  # noqa: BLE001
        pass                                  # o programa fechou: só para esta captura
    finally:
        cap.close()
        stop.set()


def watch_apps() -> None:
    """Com os Clipes ligados: grava o Discord à parte (se aberto) e, à parte também, cada outro programa que
    toca som numa saída de verdade (somados em "Outros sons"), sem o jogo, sem o Discord e sem quem manda
    som para um cabo virtual (a sua voz indo para o Discord). Assim dá para tirar a call ou a música no
    editor. Nada é injetado em programa nenhum: é a cópia do som que o Windows entrega a qualquer gravador."""
    if FAKE_SYNC:
        stop = None
        while True:
            time.sleep(0.5)
            if games_on["v"] and stop is None:
                stop = threading.Event()
                sep_spans.append([time.monotonic(), None])
                threading.Thread(target=_fake_discord, args=(stop,), daemon=True).start()
                print("discord on", flush=True)
            elif not games_on["v"] and stop is not None:
                stop.set()
                stop = None
                sep_spans[-1][1] = time.monotonic()
    if FAKE:
        return
    try:
        from ...core import procloop as pl     # primeiro: ele deixa o COM no modo certo antes do comtypes
        import comtypes
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    except Exception as e:  # noqa: BLE001
        print(f"log captura do Discord indisponível: {e}", flush=True)
        return
    root = 0
    dstop: threading.Event | None = None
    caps: dict[int, threading.Event] = {}     # pid -> parar (um por programa em "outros")
    seen: dict[int, float] = {}               # pid -> última vez que estava tocando
    me = {os.getpid(), os.getppid()}
    KEEP_IDLE = 30.0                          # quem parou de tocar segue gravado 30 s (pausa curta não perde o começo)

    def end_discord() -> None:
        nonlocal dstop, root
        if dstop is not None:
            dstop.set()
            dstop = None
        if discord_spans and discord_spans[-1][1] is None:
            discord_spans[-1][1] = time.monotonic()
        if root:
            print("discord off", flush=True)
        root = 0

    def end_others() -> None:
        for ev in caps.values():
            ev.set()
        caps.clear()
        if sep_spans and sep_spans[-1][1] is None:
            sep_spans[-1][1] = time.monotonic()

    while True:
        time.sleep(1.0)
        try:
            if not games_on["v"]:
                end_discord()
                end_others()
                continue
            if not sep_spans or sep_spans[-1][1] is not None:
                others.resize(keep_secs["v"])
                sep_spans.append([time.monotonic(), None])
                del sep_spans[:-20]
            snap = pl.snapshot()                   # uma foto da lista de processos por volta (barato)
            new_root = pl.discord_root(snap)
            if new_root != root or (dstop is not None and dstop.is_set()):
                end_discord()
                if new_root:
                    try:
                        cap = pl.ProcessCapture(new_root, pl.INCLUDE)
                    except Exception as e:  # noqa: BLE001
                        print(f"log não deu para separar o Discord: {e}", flush=True)
                        continue
                    with discord.lock:
                        discord.filled, discord.w = 0, 0
                    discord.last = time.monotonic()
                    dstop = threading.Event()
                    threading.Thread(target=_proc_reader, args=(cap, discord, dstop), daemon=True).start()
                    discord_spans.append([time.monotonic(), None])
                    del discord_spans[:-20]
                    root = new_root
                    print("discord on", flush=True)
            # quem está tocando som agora (tirando jogo, Discord, o próprio Katana e quem toca em cabo virtual)
            gpid = game_state["pid"] if game_state["pid"] > 0 else 0
            real, virt = pl.audio_pids(playing_only=True)
            now = time.monotonic()
            for pid in real:
                seen[pid] = now
            for pid in [p for p, t in seen.items() if now - t > KEEP_IDLE or p not in snap]:
                del seen[pid]
            real = set(seen)                       # tocando agora ou há menos de 30 s
            skip = {p for p in (root, gpid) if p} | me | virt
            # nem os "pais" do jogo/Discord (gravar o pai levaria o filho junto)
            blocked = (skip | set(pl.ancestors(gpid, snap=snap) if gpid else [])
                       | set(pl.ancestors(root, snap=snap) if root else []))
            pids = real - blocked
            want = set()
            for pid in pids:
                anc = set(pl.ancestors(pid, snap=snap))
                if anc & skip or anc & pids:       # filho de quem já é gravado (ou do jogo/Discord): pula
                    continue
                want.add(pid)
            for pid in list(caps):
                if pid not in want or caps[pid].is_set():
                    caps.pop(pid).set()
            for pid in want - set(caps):
                try:
                    cap = pl.ProcessCapture(pid, pl.INCLUDE)
                except Exception:  # noqa: BLE001
                    continue
                ev = threading.Event()
                caps[pid] = ev
                threading.Thread(target=_mix_reader, args=(cap, ev), daemon=True).start()
        except Exception as e:  # noqa: BLE001
            print(f"log vigia do Discord: {e}", flush=True)
            time.sleep(2)


def _mask(spans: list[list], t0: float, n: int) -> np.ndarray:
    """Quais amostras (a partir de t0, relógio monotonic) caem dentro dos intervalos."""
    ts = t0 + np.arange(n) / SR
    m = np.zeros(n, bool)
    now = time.monotonic()
    for a, b in list(spans):
        m |= (ts >= a) & (ts < (now + 1 if b is None else b))
    return m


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
    try:
        _endpoint_loop(mic, loopback=False)
    except Exception as e:  # noqa: BLE001
        print(f"log mic com horário do Windows indisponível ({e}); usando o comum", flush=True)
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
    a, _ = auto_gain(pc.last_n(n))          # o Replay de Áudio também: som do PC baixo demais sobe
    if with_mic and mic_name["v"] is not None and mic.filled:
        m, _ = auto_gain(mic.last_n(len(a)), MIC_MAX)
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


AUTO_TARGET = 10 ** (-3 / 20)      # volume automático: o pico do trecho vai para -3 dB...
AUTO_MAX = 10 ** (40 / 20)         # ...subindo no máximo +40 dB (alguns fones, ex. com Xear, entregam o som
AUTO_FLOOR = 10 ** (-75 / 20)      #    do PC ~40 dB abaixo do que a pessoa ouve); abaixo de -75 dB é silêncio
MIC_MAX = 10 ** (20 / 20)          # o mic sobe no máximo +20 dB: fala normal já chega perto disso; mais que isso
                                   # só levantaria o chiado de fundo de um clipe em que a pessoa não falou


def auto_gain(x: np.ndarray, most: float = AUTO_MAX) -> tuple[np.ndarray, float]:
    """Ganho ÚNICO para o trecho todo (não 'bombeia'): leva o pico a -3 dB. Silêncio fica silêncio."""
    peak = float(np.max(np.abs(x))) if len(x) else 0.0
    if peak < AUTO_FLOOR:
        return x, 1.0
    g = min(AUTO_TARGET / peak, most)
    return x * g, g


def tracks(t0: float, t1: float, mic_gain: float, folder: str, with_mic: bool, auto: bool = True,
           rec: bool = False) -> str:
    """Para os Clipes: faixas SEPARADAS do instante t0 ao t1 (relógio time.time()), na pasta:
    game.wav (só o jogo), discord.wav (só o Discord), other.wav (o resto do PC), mic.wav e mix.wav (tudo junto,
    a que os players tocam). Sem jogo nem Discord no trecho, other.wav = som do PC inteiro e as outras ficam de fora.

    rec=True (gravação longa, um pedaço de cada vez): sem volume automático e sem mix, em FLAC de 24 bits (som
    baixo não perde qualidade e silêncio quase não ocupa), e SEMPRE com todas as faixas (silêncio onde não tinha
    jogo/Discord), para os pedaços emendarem. Devolve os picos: o volume é decidido no fim, uma vez só."""
    import soundfile as sf
    pc.fill_gap()
    off = time.time() - time.monotonic()
    m0, m1 = t0 - off, t1 - off
    a = pc.span(m0, m1)
    n = len(a)
    gmask = _mask(game_spans, m0, n)
    has_game = bool(gmask.any())
    g = game.span(m0, m1) if has_game else np.zeros((n, 2), np.float32)
    if has_game:
        g[~gmask] = 0
    dmask = _mask(discord_spans, m0, n)
    has_discord = bool(dmask.any())
    d = np.zeros((n, 2), np.float32)
    if has_discord:
        d = discord.span(m0, m1)
        d[~dmask] = 0
    # "outros" = cada programa que toca som (sem jogo, Discord e cabo virtual), todos no relógio do Windows, o
    # mesmo das faixas do jogo e do Discord. Só onde isso não estava rodando entra o som do PC inteiro
    smask = _mask(sep_spans, m0, n)
    if smask.any():
        a[smask] = others.span(m0 + LAT, m1 + LAT)[smask]
    m = (mic.span(m0, m1) if (with_mic and mic_name["v"] is not None) else np.zeros((n, 1), np.float32)) * mic_gain
    if rec:
        os.makedirs(folder, exist_ok=True)
        wf = lambda name, x: sf.write(os.path.join(folder, name), np.clip(x, -1, 1), SR, format="FLAC",
                                      subtype="PCM_24")
        wf("other.flac", a)
        wf("game.flac", g)
        wf("discord.flac", d)
        if with_mic:
            wf("mic.flac", m)
        pk = lambda x: float(np.max(np.abs(x))) if len(x) else 0.0
        return f"{n / SR:.3f} {int(has_game)} {int(has_discord)} {pk(a + g + d):.6g} {pk(m):.6g}"
    gg = ga = gm = gd = 1.0
    if auto:
        # jogo, Discord e outros sons saem todos do mesmo ponto do Windows: UM ganho para os três, tirado da soma.
        # Assim o equilíbrio entre eles fica o que a pessoa ouviu (antes cada faixa ia sozinha ao máximo: música
        # baixinha ou um vazamento fraco ficava tão alto quanto o jogo, e o chiado subia até +40 dB)
        _, gp = auto_gain(a + g + d)
        a, g, d = a * gp, g * gp, d * gp
        gg = ga = gd = gp
        m, gm = auto_gain(m, MIC_MAX)          # o mic é outra fonte: ganho próprio, com teto menor
    mix = a + g + d + m
    peak = float(np.max(np.abs(mix))) if n else 0.0
    if peak > 0.98:
        mix *= 0.98 / peak
    w = lambda name, x: sf.write(os.path.join(folder, name), np.clip(x, -1, 1), SR, format="WAV", subtype="PCM_16")
    w("mix.wav", mix)
    w("other.wav", a)
    if has_game:
        w("game.wav", g)
    if has_discord:
        w("discord.wav", d)
    if with_mic:
        w("mic.wav", m)
    db = lambda v: 20 * np.log10(v)
    return (f"{n / SR:.3f} {db(gg):+.1f} {db(ga):+.1f} {db(gm):+.1f} {int(has_game)} "
            f"{db(gd):+.1f} {int(has_discord)}")


def levels() -> None:
    while True:
        time.sleep(0.1)
        if time.monotonic() - pc.last > 0.3:
            pc.db = -120.0
        print(f"lv {pc.filled / SR:.1f} {pc.db:.1f} {mic.db if mic_name['v'] is not None else -120.0:.1f}", flush=True)


def main() -> None:
    for fn in (capture_pc, capture_mic, levels, watch_games, watch_apps):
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
            elif parts[0] == "games":
                games_on["v"] = parts[1] == "1"
                for r in (game, discord, others):   # só ocupa memória quando os Clipes pedem
                    r.resize(keep_secs["v"] if games_on["v"] else 1)
                print("ok", flush=True)
            elif parts[0] == "keep":
                set_keep(float(parts[1]))
                print("ok", flush=True)
            elif parts[0] == "tracks":
                # tracks <t0> <t1> <ganho_mic> <pasta> <mic 0|1>   ("=1.0" = sem volume automático)
                _, t0, t1, gain, rest = line.strip().split(" ", 4)
                folder, wm = rest.rsplit(" ", 1)
                auto = not gain.startswith("=")
                got = tracks(float(t0), float(t1), float(gain.lstrip("=")), folder, wm == "1", auto)
                print(f"ok {got}", flush=True)
            elif parts[0] == "rtracks":
                # rtracks <t0> <t1> <pasta> <mic 0|1>   (um pedaço da gravação longa)
                _, t0, t1, rest = line.strip().split(" ", 3)
                folder, wm = rest.rsplit(" ", 1)
                got = tracks(float(t0), float(t1), 1.0, folder, wm == "1", auto=False, rec=True)
                print(f"ok {got}", flush=True)
            elif parts[0] == "quit":
                break
        except Exception as e:  # noqa: BLE001
            print(f"err {e}", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
