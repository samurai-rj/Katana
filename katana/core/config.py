"""Configuração persistente em DATA\\config.json (salva com atraso para não martelar o disco)."""
from __future__ import annotations

import json
import logging
import threading

from . import paths

log = logging.getLogger("katana.config")

DEFAULTS: dict = {
    "app": {
        "open_on_start": True,   # mostrar a janela quando o Katana abre (fora do início com o Windows)
        "first_run": True,
    },
    "modules": {},               # id -> {"enabled": bool, ...configurações do módulo}
    # links de clipes (clips/cloud.py): ligado, prazo, aceite dos termos, número aleatório desta instalação
    # e os links criados (com a senha de apagar de cada um)
    "update": {"auto": True},    # procurar versão nova sozinho (instalar é sempre com um clique seu)
    "share": {"enabled": True, "server": "https://katana-clips.katana-clips.workers.dev", "days": 7, "agreed": False,
              "install": "", "links": []},
}


def _merge(base: dict, over: dict) -> dict:
    out = {}
    for k, v in base.items():
        if isinstance(v, dict) and isinstance(over.get(k), dict):
            out[k] = _merge(v, over[k])
        else:
            out[k] = over.get(k, json.loads(json.dumps(v)))
    for k, v in over.items():
        out.setdefault(k, v)
    return out


class Config:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._timer: threading.Timer | None = None
        try:
            data = json.loads(paths.CONFIG.read_text(encoding="utf-8"))
        except FileNotFoundError:
            data = {}
        except Exception:
            log.exception("config.json ilegível; guardando cópia e usando o padrão")
            try:
                paths.CONFIG.replace(paths.CONFIG.with_suffix(".bad.json"))
            except OSError:
                pass
            data = {}
        self.data = _merge(DEFAULTS, data)

    def __getitem__(self, k):
        return self.data[k]

    def module(self, mid: str) -> dict:
        with self._lock:
            return self.data["modules"].setdefault(mid, {"enabled": False})

    def save(self, delay: float = 0.8) -> None:
        with self._lock:
            if self._timer:
                self._timer.cancel()
            self._timer = threading.Timer(delay, self.flush)
            self._timer.daemon = True
            self._timer.start()

    def flush(self) -> None:
        with self._lock:
            if self._timer:
                self._timer.cancel()
                self._timer = None
            paths.CONFIG.parent.mkdir(parents=True, exist_ok=True)
            tmp = paths.CONFIG.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(paths.CONFIG)
