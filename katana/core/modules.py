"""Sistema de módulos: cada ferramenta do Katana liga e desliga sozinha.

Um módulo novo é uma subclasse de Module registrada em katana/modules/__init__.py.
"""
from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from .config import Config

log = logging.getLogger("katana.modules")


class Module:
    id: str = ""
    name: str = ""
    desc: str = ""
    icon: str = ""          # nome do ícone na interface (ui/app.js → ICONS)
    hint: str = ""          # dica curta mostrada no cartão (ex.: como configurar o Discord)
    ready: bool = True      # False = aparece como "em breve" e não liga
    needs_admin: bool = False

    def __init__(self, config: "Config", changed: Callable[[], None]) -> None:
        self.config = config
        self._changed = changed   # avisa a interface/bandeja que algo mudou
        self.running = False
        self.error = ""

    # ------------------------------------------------------------ para sobrescrever
    def start(self) -> None:
        """Liga o módulo. Pode levantar exceção com mensagem amigável."""

    def stop(self) -> None:
        """Desliga e libera tudo (threads, dispositivos, arquivos)."""

    def status(self) -> tuple[str, str]:
        """(texto curto, nível): nível = ok | off | warn | error."""
        if self.error:
            return self.error, "error"
        return ("Ligado", "ok") if self.running else ("Desligado", "off")

    def settings(self) -> list[dict]:
        """Campos de configuração mostrados no cartão, na ordem. Cada campo:
        {"key", "label", "type": "bool"|"range"|"select", "value",
         range: "min", "max", "step", "unit" | select: "options": [{"value", "label"}]}
        """
        return []

    def set_setting(self, key: str, value) -> None:
        raise KeyError(key)

    def live(self) -> dict | None:
        """Dados que mudam rápido (medidores), mandados ~12x por segundo com a janela aberta."""
        return None

    # ------------------------------------------------------------ utilidades
    @property
    def cfg(self) -> dict:
        return self.config.module(self.id)

    def notify_changed(self) -> None:
        self._changed()

    def snapshot(self) -> dict:
        text, level = self.status()
        return {
            "id": self.id, "name": self.name, "desc": self.desc, "icon": self.icon, "hint": self.hint,
            "ready": self.ready, "enabled": bool(self.cfg.get("enabled")) and self.ready,
            "running": self.running, "status": text, "level": level,
            "settings": self.settings() if self.ready else [],
        }


class Registry:
    def __init__(self, config: "Config", classes: list[type[Module]]) -> None:
        self.config = config
        self._lock = threading.RLock()
        self._listeners: list[Callable[[], None]] = []
        self.modules: dict[str, Module] = {}
        for cls in classes:
            self.modules[cls.id] = cls(config, self._emit)

    def on_change(self, fn: Callable[[], None]) -> None:
        self._listeners.append(fn)

    def _emit(self) -> None:
        for fn in list(self._listeners):
            try:
                fn()
            except Exception:
                log.exception("ouvinte de mudança falhou")

    # ------------------------------------------------------------ ligar/desligar
    def _start(self, m: Module) -> None:
        m.error = ""
        try:
            m.start()
            m.running = True
            log.info("módulo %s ligado", m.id)
        except Exception as e:
            m.running = False
            m.error = str(e) or e.__class__.__name__
            log.exception("módulo %s não ligou", m.id)

    def _stop(self, m: Module) -> None:
        if not m.running:
            m.error = ""
            return
        try:
            m.stop()
            log.info("módulo %s desligado", m.id)
        except Exception:
            log.exception("módulo %s falhou ao desligar", m.id)
        m.running = False
        m.error = ""

    def set_enabled(self, mid: str, on: bool) -> None:
        with self._lock:
            m = self.modules[mid]
            if not m.ready:
                return
            m.cfg["enabled"] = on
            self.config.save()
            if on and not m.running:
                self._start(m)
            elif not on:
                self._stop(m)
        self._emit()

    def set_setting(self, mid: str, key: str, value) -> None:
        with self._lock:
            self.modules[mid].set_setting(key, value)
            self.config.save()
        self._emit()

    def start_saved(self) -> None:
        """Liga o que estava ligado da última vez."""
        with self._lock:
            for m in self.modules.values():
                if m.ready and m.cfg.get("enabled"):
                    self._start(m)
        self._emit()

    def stop_all(self) -> None:
        with self._lock:
            for m in self.modules.values():
                self._stop(m)

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [m.snapshot() for m in self.modules.values()]
