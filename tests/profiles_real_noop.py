"""Testa a troca de dispositivo no Windows DE VERDADE, sem mudar nada no seu áudio:
aplica um perfil idêntico ao estado atual (mesma saída, mesmo mic, mesmos volumes) e confere
que tudo continuou igual. Rode com:  .venv\\Scripts\\python.exe tests\\profiles_real_noop.py
"""
import os
import sys
from pathlib import Path

os.environ.pop("KATANA_AUDIODEV_FAKE", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from katana.modules.audio_profiles import DevClient  # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


c = DevClient()
before = c.call({"cmd": "state"})
names = {d["id"]: d["name"] for d in before["outputs"] + before["inputs"]}
print("  info  agora:", names.get(before["default_out"]), "/", names.get(before["default_in"]),
      f"/ volumes {before['vol_out']}% {before['vol_in']}%")
check("lê dispositivos e volumes", before["outputs"] and before["inputs"] and before["vol_out"] is not None)
comm_same = before["comm_out"] == before["default_out"] and before["comm_in"] == before["default_in"]
after = c.call({"cmd": "apply", "out": before["default_out"], "in": before["default_in"], "comm": comm_same,
                "vol_out": before["vol_out"], "vol_in": before["vol_in"]})
check("SetDefaultDevice + volume rodaram sem erro", after.get("ok"))
same = all(after[k] == before[k] for k in ("default_out", "default_in", "comm_out", "comm_in", "vol_out", "vol_in"))
check("nada mudou no seu áudio", same, {k: (before[k], after[k]) for k in ("vol_out", "vol_in")})
c.close()
print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
