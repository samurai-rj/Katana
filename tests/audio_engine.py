"""Teste do motor de áudio em modo 'sem saída' (KATANA_NULL_OUT=1).

Abre o microfone de verdade só para ver se os blocos chegam no ritmo certo e passam pela
cadeia do Microfone Limpo. Não grava nada e não toca nada (nem no VB-Cable, nem no fone).
Rode com:  .venv\\Scripts\\python.exe tests\\audio_engine.py
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ["KATANA_NULL_OUT"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from katana.core import audio  # noqa: E402
from katana.modules.clean_mic import dsp  # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "")


mics = audio.list_mics()
check("lista microfones físicos (sem CABLE)", mics and not any("cable" in m.lower() for m in mics), mics)
mic = audio.default_mic()
check("escolhe um microfone físico por padrão", mic and "cable" not in mic.lower(), mic)
check("VB-Cable instalado", audio.has_cable())
print("  info  StreamDeck rodando agora:", audio.streamdeck_running())

chain = dsp.Chain("natural", 0.75)
pipe = audio.MicPipeline(chain.process, mic)
pipe.start()
time.sleep(3.0)
blocks = pipe.blocks
check("~100 blocos de 10 ms por segundo", 270 <= blocks <= 330, f"{blocks} blocos em 3 s")
check("nenhum bloco lento (>8 ms)", pipe.slow_blocks == 0, pipe.slow_blocks)
if pipe.zero_blocks >= blocks - 5:
    print("  info  o microfone está mandando silêncio absoluto (no mudo do Windows?) — medidores em -120 é o certo")
    time.sleep(0.5)
    check("detecta 'sem sinal' depois de 3 s", pipe.silent, f"{pipe.zero_blocks} blocos zerados")
else:
    check("medidores atualizando", chain.meters["in"] > -120, {k: chain.meters[k] for k in ("in", "out", "gate", "vad")})
pipe.stop()
time.sleep(0.3)
after = pipe.blocks
time.sleep(0.5)
check("parou de verdade", pipe.blocks == after and not pipe.ok)
print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
