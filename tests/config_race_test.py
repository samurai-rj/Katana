"""Salvar a configuração enquanto outra parte do Katana mexe nela (ex.: a faxina dos links) não pode falhar.
Rode com:  .venv\\Scripts\\python.exe tests\\config_race_test.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="katana-cfg-"))
os.environ["KATANA_DATA"] = str(TMP / "data")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from katana.core import paths  # noqa: E402
from katana.core.config import Config  # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("  ok  " if cond else "FALHOU"), name, ("— " + str(detail)) if detail else "", flush=True)


try:
    cfg = Config()
    links = cfg.data["share"]["links"]
    for i in range(300):
        links.append({"id": f"id{i:05d}", "url": "https://x/c/" + str(i), "key": f"{i}:{i}", "done": True})
    stop = threading.Event()

    def faxina():                       # como cloud.sweep: muda campos dos registros o tempo todo
        n = 0
        while not stop.is_set():
            x = links[n % len(links)]
            x["missing_since"] = time.time()
            x.pop("missing_since", None)
            x["ino"] = n
            n += 1

    t = threading.Thread(target=faxina, daemon=True)
    t.start()
    errors = []
    t0 = time.monotonic()
    while time.monotonic() - t0 < 2:
        try:
            cfg.flush()
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))
    stop.set()
    t.join()
    check("salvar com os links mudando ao mesmo tempo nunca falha", not errors, f"{len(errors)} falhas: {errors[:2]}")
    cfg.flush()
    saved = json.loads(paths.CONFIG.read_text(encoding="utf-8"))
    check("o arquivo salvo é válido e tem todos os links", len(saved["share"]["links"]) == 300)
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\nRESULTADO:", "OK" if ok else "FALHOU")
sys.exit(0 if ok else 1)
