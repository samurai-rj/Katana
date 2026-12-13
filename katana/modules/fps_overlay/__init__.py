"""Overlay de FPS: um quadrinho por cima do jogo com FPS, 1% mais lentos, CPU e GPU.

O FPS vem dos eventos de desempenho do Windows (katana/core/fps.py), sem injetar nada no jogo. Mede o programa
em primeiro plano (ou o processo dele que mais desenha quadros, se for um "lançador" com o jogo como filho).
"""
from __future__ import annotations

import logging

from ...core import notify
from ...core.hotkeys import hotkeys, label
from ...core.modules import Module, change_hotkey, hotkey_field
from .overlay import CORNERS, Overlay

log = logging.getLogger("katana.fps_overlay")

DEFAULT_HK = "ctrl+alt+f11"
WHEN = {"game": "Só com jogo em tela cheia", "always": "Sempre (programa em primeiro plano)"}
SIZES = {"0.85": "Pequeno", "1.0": "Médio", "1.3": "Grande"}
NO_PERM = ("Sem permissão para medir FPS: mostrando só CPU e GPU. Para liberar, um administrador coloca a sua "
           "conta no grupo \"Usuários de log de desempenho\" e você entra de novo no Windows.")


class FpsOverlay(Module):
    id = "fps_overlay"
    name = "Overlay de FPS"
    desc = "FPS, quadros lentos, CPU e GPU num canto da tela enquanto você joga."
    icon = "fps"
    category = "game"
    hint = ("Mede pelos eventos de desempenho do Windows, sem entrar no jogo (sem risco com anti-cheat). Aparece em "
            "janela sem borda e na tela cheia normal do Windows 10/11; na tela cheia exclusiva antiga, não.")

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self.monitor = None
        self.system = None
        self.overlay: Overlay | None = None
        self._hid: int | None = None
        self.fps_error = ""
        self.visible = True
        self.last: dict = {}

    def _get(self, key, default):
        return self.cfg.get(key, default)

    @property
    def combo(self) -> str:
        return self._get("hotkey", DEFAULT_HK)

    # ------------------------------------------------------------ liga/desliga
    def start(self) -> None:
        from ...core import fps
        try:
            self._hid = hotkeys.register(self.combo, self.toggle)
        except RuntimeError:
            self._hid = None
            notify.show(f"{label(self.combo)} já é de outro programa: escolha outro atalho no Overlay de FPS.")
        self.fps_error = ""
        self.monitor = fps.Monitor()
        try:
            self.monitor.start()
        except PermissionError:
            self.monitor = None
            self.fps_error = NO_PERM
        except Exception as e:  # noqa: BLE001
            log.warning("FPS indisponível: %s", e)
            self.monitor = None
            self.fps_error = f"FPS indisponível ({e}): mostrando só CPU e GPU."
        self.system = fps.System()
        self.visible = True
        self.overlay = Overlay(self._panel)
        self.running = True

    def stop(self) -> None:
        self.running = False
        if self._hid is not None:
            hotkeys.unregister(self._hid)
            self._hid = None
        if self.overlay:
            self.overlay.close()
            self.overlay = None
        if self.monitor:
            self.monitor.stop()
            self.monitor = None
        self.system = None

    def toggle(self) -> None:
        self.visible = not self.visible
        self.notify_changed()

    # ------------------------------------------------------------ o que mostrar (chamado ~2x/s pela thread do overlay)
    def _target(self):
        """(hwnd, pid, nome) do programa a medir, ou None para esconder."""
        import ctypes
        from ctypes import byref, wintypes

        from ...core import procloop
        if self._get("when", "game") == "game":
            g = procloop.foreground_game()
            if not g:
                return None
            pid, name = g
            hwnd = ctypes.windll.user32.GetForegroundWindow()
        else:
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            p = wintypes.DWORD()
            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, byref(p))
            pid = p.value
            if not pid:
                return None
            name = procloop._proc_name(pid) or ""
        return hwnd, pid, name

    def _fps_for(self, pid: int) -> dict | None:
        """Estatística do programa; se ele mesmo não desenha (lançador), do parente que mais desenha."""
        fr = self.monitor.frames
        st = fr.stats(pid)
        if st:
            return st
        import psutil
        try:
            p = psutil.Process(pid)
            family = {c.pid for c in p.children(recursive=True)} | {pp.pid for pp in p.parents()[:2]}
        except Exception:  # noqa: BLE001
            return None
        act = {k: v for k, v in fr.active().items() if k in family}
        return fr.stats(max(act, key=act.get)) if act else None

    def _panel(self) -> dict | None:
        if not (self.running and self.visible):
            return None
        t = self._target()
        if not t:
            self.last = {}
            return None
        hwnd, pid, name = t
        st = self._fps_for(pid) if self.monitor else None
        sysv = self.system.read() if self.system else {}
        rows = []
        if self._get("show_low", True) and st:
            low = f"{st['low1']:.0f}" if st.get("low1") else "…"
            rows.append(("1% low", f"{low} FPS"))
        if self._get("show_ms", False) and st:
            rows.append(("Quadro", f"{st['ms']:.1f} ms"))
        if self._get("show_cpu", True) and sysv.get("cpu") is not None:
            rows.append(("CPU", f"{sysv['cpu']:.0f}%"))
        if self._get("show_gpu", True) and sysv.get("gpu") is not None:
            temp = f" · {sysv['gpu_temp']:.0f}°C" if sysv.get("gpu_temp") is not None else ""
            rows.append(("GPU", f"{sysv['gpu']:.0f}%{temp}"))
        fps_txt = f"{st['fps']:.0f}" if st else "—"
        self.last = {"app": name, "fps": round(st["fps"]) if st else None}
        return {"rows": rows, "fps": fps_txt, "corner": self._get("corner", "tl"),
                "scale": float(self._get("size", "1.0")), "hide_in_capture": not self._get("in_clips", False),
                "hwnd_ref": hwnd}

    # ------------------------------------------------------------ cartão
    def status(self):
        if self.error:
            return self.error, "error"
        if not self.running:
            return "Desligado", "off"
        if self.fps_error:
            return self.fps_error, "warn"
        hk = f" · {label(self.combo)} mostra/esconde" if self._hid is not None else " · sem atalho (escolha um)"
        return ("Ligado" if self.visible else "Escondido") + hk, "ok"

    def live(self) -> dict | None:
        return dict(self.last) if self.running else None

    def settings(self) -> list[dict]:
        sel = lambda key, lab, val, opts: {"key": key, "label": lab, "type": "select", "value": val,  # noqa: E731
                                           "options": [{"value": k, "label": v} for k, v in opts.items()]}
        b = lambda key, lab, dflt: {"key": key, "label": lab, "type": "bool", "value": bool(self._get(key, dflt))}  # noqa: E731
        return [
            hotkey_field(self.combo),
            sel("when", "Quando mostrar", self._get("when", "game"), WHEN),
            sel("corner", "Posição", self._get("corner", "tl"), CORNERS),
            sel("size", "Tamanho", str(self._get("size", "1.0")), SIZES),
            b("show_low", "Mostrar 1% low (os quadros mais lentos)", True),
            b("show_ms", "Mostrar tempo de quadro (ms)", False),
            b("show_cpu", "Mostrar CPU", True),
            b("show_gpu", "Mostrar GPU", True),
            b("in_clips", "Aparecer nos clipes e gravações", False),
        ]

    def set_setting(self, key: str, value) -> None:
        if key == "hotkey":
            if self.running and self._hid is None:          # estava sem atalho: registra o novo direto
                from ...core.hotkeys import normalize, taken_by
                combo = normalize(value)
                other = taken_by(self.config, self.id, combo)
                if other:
                    raise ValueError(f"{label(combo)} já é do {other}. Escolha outra combinação.")
                try:
                    self._hid = hotkeys.register(combo, self.toggle)
                except RuntimeError:
                    raise RuntimeError(f"{label(combo)} já é usado por outro programa. Escolha outra.") from None
                self.cfg["hotkey"] = combo
            else:
                _, self._hid = change_hotkey(self, value, self.toggle, self.combo, self._hid)
        elif key in ("when", "corner", "size"):
            opts = {"when": WHEN, "corner": CORNERS, "size": SIZES}[key]
            if str(value) not in opts:
                raise ValueError(value)
            self.cfg[key] = str(value)
        elif key in ("show_low", "show_ms", "show_cpu", "show_gpu", "in_clips"):
            self.cfg[key] = bool(value)
        else:
            raise KeyError(key)
