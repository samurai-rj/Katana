"""Volume automático das faixas dos Clipes: mantém o equilíbrio do som do PC e não estoura o chiado do mic.

Enche os anéis do worker com sinais de nível conhecido (sem tocar nem gravar nada de verdade) e chama tracks().
Rode com:  .venv\\Scripts\\python.exe tests\\autogain_test.py
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from katana.modules.replay import worker as w  # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


def tone(db: float, hz: float, n: int, ch: int) -> np.ndarray:
    k = np.arange(n)
    x = (10 ** (db / 20) * np.sin(2 * np.pi * hz * k / w.SR)).astype(np.float32)
    return np.repeat(x[:, None], ch, axis=1)


def rms_db(x: np.ndarray) -> float:
    return 20 * np.log10(float(np.sqrt(np.mean(np.asarray(x, np.float64) ** 2))) + 1e-12)


def fill(secs: float, mic: np.ndarray) -> tuple[float, float]:
    """Põe 'secs' segundos de jogo/Discord/outros/mic terminando agora. Devolve (t0, t1) em time.time()."""
    n = int(secs * w.SR)
    now = time.monotonic()
    for r, keep in ((w.pc, 1), (w.mic, 1), (w.game, 1), (w.discord, 1)):
        r.resize(secs + 5)
        r.filled, r.w = 0, 0
    w.others.resize(secs + 5)
    w.game.put(tone(-50, 300, n, 2), now)
    w.discord.put(tone(-60, 700, n, 2), now)
    w.others.add(tone(-70, 1100, n, 2), now)
    w.pc.put(np.zeros((n, 2), np.float32), now)
    w.mic.put(mic, now)
    w.game_spans[:] = [[now - secs - 1, None]]
    w.discord_spans[:] = [[now - secs - 1, None]]
    w.sep_spans[:] = [[now - secs - 1, None]]
    w.mic_name["v"] = ""
    off = time.time() - time.monotonic()
    return now - secs + 0.5 + off, now - 0.5 + off


def run(mic: np.ndarray, label: str) -> dict:
    t0, t1 = fill(6, mic)
    folder = Path(tempfile.mkdtemp(prefix="katana-autogain-"))
    r = w.tracks(t0, t1, 1.0, str(folder), True).split()
    out = {k: sf.read(folder / f"{k}.wav", dtype="float32")[0] for k in ("game", "discord", "other", "mic", "mix")}
    for f in folder.iterdir():
        f.unlink()
    folder.rmdir()
    gains = {"jogo": float(r[1]), "outros": float(r[2]), "mic": float(r[3]), "discord": float(r[5])}
    lv = {k: rms_db(v) for k, v in out.items()}
    print(f"  info  [{label}] ganhos (dB) {gains}; níveis (dB) " + ", ".join(f"{k} {v:.1f}" for k, v in lv.items()))
    return {"g": gains, "lv": lv, "mix": out["mix"]}


# 1) mic só com chiado (-65 dB): a pessoa não falou
noise = (10 ** (-65 / 20) * np.random.default_rng(1).standard_normal((6 * w.SR, 1))).astype(np.float32)
a = run(noise, "mic sem fala")
check("jogo, Discord e outros sobem o MESMO tanto", len({round(a["g"][k], 1) for k in ("jogo", "outros", "discord")}) == 1,
      a["g"])
check("equilíbrio mantido: jogo 10 dB acima do Discord", abs((a["lv"]["game"] - a["lv"]["discord"]) - 10) < 0.5,
      f'{a["lv"]["game"] - a["lv"]["discord"]:.1f} dB')
check("equilíbrio mantido: Discord 10 dB acima dos outros sons", abs((a["lv"]["discord"] - a["lv"]["other"]) - 10) < 0.5,
      f'{a["lv"]["discord"] - a["lv"]["other"]:.1f} dB')
check("chiado do mic sobe no máximo +20 dB", a["g"]["mic"] <= 20.05, f'{a["g"]["mic"]:+.1f} dB')
check("no 'Tudo junto' o chiado fica bem abaixo do jogo", a["lv"]["mic"] < a["lv"]["game"] - 20,
      f'mic {a["lv"]["mic"]:.1f} dB x jogo {a["lv"]["game"]:.1f} dB')

# 2) mic com fala normal (-20 dB)
speech = tone(-20, 200, 6 * w.SR, 1)
b = run(speech, "mic com fala")
# a voz fica um pouco à frente do jogo (o normal num clipe), sem sumir nem abafar o jogo
check("fala normal fica na frente do jogo, sem abafar", -3 <= b["lv"]["mic"] - b["lv"]["game"] <= 10,
      f'mic {b["lv"]["mic"]:.1f} dB x jogo {b["lv"]["game"]:.1f} dB')
peak = float(np.max(np.abs(b["mix"])))
check("'Tudo junto' não estoura", peak <= 0.99, f"pico {peak:.3f}")

print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
