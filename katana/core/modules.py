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

# a janela do Katana está aberta? (módulos que só precisam de dados "ao vivo" para a tela olham isto)
ui_visible = threading.Event()


class Module:
    id: str = ""
    name: str = ""
    desc: str = ""
    icon: str = ""          # nome do ícone na interface (ui/app.js → ICONS)
    hint: str = ""          # dica curta mostrada no cartão (ex.: como configurar o Discord)
    ready: bool = True      # False = aparece como "em breve" e não liga
    needs_admin: bool = False
    category: str = "audio"  # em qual quadro da tela Módulos aparece (ver CATEGORIES)
    registry: "Registry | None" = None   # preenchido pelo Registry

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
            "category": self.category,
            "ready": self.ready, "enabled": bool(self.cfg.get("enabled")) and self.ready,
            "running": self.running, "status": text, "level": level,
            "settings": self.settings() if self.ready else [],
        }


CATEGORIES = [   # ordem e títulos dos quadros da tela Módulos
    {"id": "audio", "name": "Áudio", "desc": "Microfone, som do PC e dispositivos"},
    {"id": "video", "name": "Clipes e vídeo", "desc": "Gravação da tela e clipes do jogo"},
    {"id": "game", "name": "Jogo", "desc": "Para quando você está jogando"},
    {"id": "other", "name": "Outros", "desc": ""},
]


# ------------------------------------------------------------ campos usados por mais de um módulo
MIN_SECS, MAX_SECS = 5, 600


def duration_field(secs: int, label: str = "Quanto tempo salvar", note: str = "") -> dict:
    return {"key": "secs", "label": label, "type": "duration", "value": int(secs),
            "min": MIN_SECS, "max": MAX_SECS, "note": note,
            "presets": [15, 30, 60, 120, 300]}


def parse_secs(value) -> int:
    """Aceita número de segundos (ou "m:ss"). Levanta ValueError com texto para a pessoa."""
    try:
        if isinstance(value, str) and ":" in value:
            m, s = value.split(":", 1)
            v = int(m or 0) * 60 + int(s or 0)
        else:
            v = int(round(float(value)))
    except (TypeError, ValueError):
        raise ValueError("Tempo inválido") from None
    if not MIN_SECS <= v <= MAX_SECS:
        raise ValueError(f"Escolha entre {MIN_SECS} segundos e {MAX_SECS // 60} minutos")
    return v


def hotkey_field(combo: str) -> dict:
    from .hotkeys import label, warning
    return {"key": "hotkey", "label": "Atalho", "type": "hotkey", "value": combo, "text": label(combo),
            "warn": warning(combo)}


def change_hotkey(m: "Module", value, callback, current: str, hid: int | None) -> tuple[str, int | None]:
    """Troca o atalho de um módulo. Devolve (combinação, id do registro). Se não der, mantém o antigo."""
    from .hotkeys import hotkeys, label, normalize, taken_by
    combo = normalize(value)
    other = taken_by(m.config, m.id, combo)
    if other:
        raise ValueError(f"{label(combo)} já é do {other}. Escolha outra combinação.")
    if m.running and combo != current:
        try:
            new = hotkeys.register(combo, callback)
        except RuntimeError:
            raise RuntimeError(f"{label(combo)} já é usado por outro programa (Discord, Medal, o próprio jogo…). "
                               "Escolha outra combinação.") from None
        if hid is not None:
            hotkeys.unregister(hid)
        hid = new
    m.cfg["hotkey"] = combo
    return combo, hid


class Registry:
    def __init__(self, config: "Config", classes: list[type[Module]]) -> None:
        self.config = config
        self._lock = threading.RLock()
        self._listeners: list[Callable[[], None]] = []
        self.modules: dict[str, Module] = {}
        for cls in classes:
            self.modules[cls.id] = cls(config, self._emit)
        for m in self.modules.values():
            m.registry = self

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
