"""Ícone perto do relógio: abrir a janela, ligar/desligar módulos, iniciar com o Windows, sair."""
from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

import pystray

from . import brand, startup

if TYPE_CHECKING:
    from ..app import App

log = logging.getLogger("katana.tray")


class Tray:
    def __init__(self, app: "App") -> None:
        self.app = app
        self.icon = pystray.Icon("katana", brand.icon(64), "Katana", pystray.Menu(self._items))
        self._ready = threading.Event()     # o ícone já está perto do relógio (antes disso o Windows recusa avisos)

    def _items(self):
        yield pystray.MenuItem("Abrir Katana", lambda: self.app.show(), default=True)
        yield pystray.Menu.SEPARATOR
        for m in self.app.registry.modules.values():
            if not m.ready:
                continue
            yield pystray.MenuItem(m.name, self._toggle(m.id),
                                   checked=lambda _, mid=m.id: self.app.registry.modules[mid].running)
        # submenus de módulos ligados (ex.: Perfis de Áudio → Fone / Caixa)
        for m in self.app.registry.modules.values():
            if not (m.running and hasattr(m, "tray_items")):
                continue
            try:
                items = m.tray_items()
            except Exception:
                log.debug("tray_items falhou", exc_info=True)
                continue
            if items:
                sub = [pystray.MenuItem(label, (lambda cb: lambda: cb())(cb), checked=lambda _, c=chk: c, radio=True)
                       for label, cb, chk in items]
                yield pystray.MenuItem(getattr(m, "tray_label", m.name), pystray.Menu(*sub))
        from . import updater
        if updater.state["status"] in ("available", "downloading", "installing"):
            yield pystray.Menu.SEPARATOR
            yield pystray.MenuItem(f"Atualizar para a v{updater.state['version']}", lambda: self.app.update_install())
        yield pystray.Menu.SEPARATOR
        yield pystray.MenuItem("Iniciar com o Windows", lambda: self.app.set_startup(not startup.is_enabled()),
                               checked=lambda _: startup.is_enabled())
        yield pystray.MenuItem("Sair", lambda: self.app.quit())

    def _toggle(self, mid: str):
        def go():
            m = self.app.registry.modules[mid]
            self.app.registry.set_enabled(mid, not m.running)
        return go

    def refresh(self) -> None:
        mods = self.app.registry.modules.values()
        on = [m.name for m in mods if m.running]
        err = any(m.error for m in mods)
        title = "Katana — " + (", ".join(on) if on else "nada ligado")
        if err:
            title += " (erro)"
        try:
            self.icon.title = title[:120]
            self.icon.update_menu()
        except Exception:
            pass

    def notify(self, text: str) -> None:
        """Mostra um aviso perto do relógio. Se o ícone ainda não apareceu (Katana acabou de abrir), espera ele."""
        def go():
            if not self._ready.wait(15):
                log.info("aviso não mostrado (ícone da bandeja não apareceu): %s", text)
                return
            try:
                self.icon.notify(text, "Katana")
            except Exception:
                log.debug("notificação falhou", exc_info=True)

        if self._ready.is_set():
            go()
        else:
            threading.Thread(target=go, name="tray-notify", daemon=True).start()

    def start(self) -> None:
        def setup(icon):
            icon.visible = True
            self.refresh()
            self._ready.set()
        threading.Thread(target=self.icon.run, args=(setup,), name="tray", daemon=True).start()

    def stop(self) -> None:
        try:
            self.icon.stop()
        except Exception:
            pass
