"""Módulo de teste (só aparece com KATANA_DEV=1): valida ligar/desligar, erro e configurações."""
from __future__ import annotations

import threading
import time

from ..core.modules import Module


class Demo(Module):
    id = "demo"
    name = "Módulo de teste"
    desc = "Só existe no modo de desenvolvimento. Conta segundos enquanto está ligado."
    icon = "flask"
    category = "other"

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self._stop = threading.Event()
        self.seconds = 0

    def start(self) -> None:
        if self.cfg.get("fail"):
            raise RuntimeError("Falha simulada ao ligar")
        self._stop.clear()
        self.seconds = 0

        def tick():
            while not self._stop.wait(1):
                self.seconds += 1
                self.notify_changed()

        threading.Thread(target=tick, name="demo", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def status(self):
        if self.running:
            return f"Ligado há {self.seconds} s", "ok"
        return super().status()

    def settings(self) -> list[dict]:
        return [{"key": "fail", "label": "Simular falha ao ligar", "type": "bool", "value": bool(self.cfg.get("fail"))}]

    def set_setting(self, key, value) -> None:
        if key != "fail":
            raise KeyError(key)
        self.cfg["fail"] = bool(value)
