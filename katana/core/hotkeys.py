"""Atalhos globais pelo jeito oficial do Windows (RegisterHotKey).

Não lê o teclado: o Windows só avisa quando a combinação registrada é apertada. Por isso
antivírus não confunde com keylogger (diferente de bibliotecas que "escutam" todas as teclas).
"""
from __future__ import annotations

import ctypes
import logging
import queue
import threading
from ctypes import wintypes
from typing import Callable

log = logging.getLogger("katana.hotkeys")
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32")

WM_HOTKEY = 0x0312
WM_APP = 0x8000
MOD = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
MOD_NOREPEAT = 0x4000

# combinações oferecidas na interface. Um atalho global "rouba" a tecla de todos os programas, então
# ficam de fora as que jogos e navegadores usam (F8, Ctrl+Shift+R...). Ctrl+Alt+R costuma estar com
# Medal/overlays de gravação, por isso não é o padrão.
CHOICES = {
    "ctrl+alt+f10": "Ctrl + Alt + F10",
    "ctrl+alt+f9": "Ctrl + Alt + F9",
    "ctrl+alt+f12": "Ctrl + Alt + F12",
    "ctrl+alt+r": "Ctrl + Alt + R",
    "ctrl+alt+s": "Ctrl + Alt + S",
}
DEFAULT = "ctrl+alt+f10"


def parse(combo: str) -> tuple[int, int]:
    mods, vk = 0, 0
    for part in combo.lower().split("+"):
        if part in MOD:
            mods |= MOD[part]
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        elif part.startswith("f") and part[1:].isdigit():
            vk = 0x70 + int(part[1:]) - 1      # VK_F1 = 0x70
        else:
            raise ValueError(f"tecla desconhecida: {part}")
    if not vk:
        raise ValueError("falta a tecla principal")
    return mods, vk


def label(combo: str) -> str:
    return CHOICES.get(combo, combo.upper())


class _Hotkeys:
    """Uma thread com fila de mensagens do Windows. Registrar/desregistrar roda nela
    (o Windows exige que seja a mesma thread que recebe o WM_HOTKEY)."""

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._tid = 0
        self._ready = threading.Event()
        self._ops: queue.Queue = queue.Queue()
        self._callbacks: dict[int, Callable[[], None]] = {}
        self._next_id = 1
        self._lock = threading.Lock()

    def _ensure(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._ready.clear()
            self._thread = threading.Thread(target=self._loop, name="hotkeys", daemon=True)
            self._thread.start()
        self._ready.wait(3)

    def _loop(self) -> None:
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)   # cria a fila desta thread
        self._tid = kernel32.GetCurrentThreadId()
        self._ready.set()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                cb = self._callbacks.get(msg.wParam)
                if cb:
                    threading.Thread(target=self._safe, args=(cb,), daemon=True).start()
            elif msg.message == WM_APP:
                while not self._ops.empty():
                    fn, done, box = self._ops.get()
                    try:
                        box.append(fn())
                    except Exception as e:  # noqa: BLE001
                        box.append(e)
                    done.set()

    @staticmethod
    def _safe(cb) -> None:
        try:
            cb()
        except Exception:
            log.exception("atalho falhou")

    def _run(self, fn):
        self._ensure()
        done, box = threading.Event(), []
        self._ops.put((fn, done, box))
        user32.PostThreadMessageW(self._tid, WM_APP, 0, 0)
        if not done.wait(3):
            raise RuntimeError("o sistema de atalhos não respondeu")
        if isinstance(box[0], Exception):
            raise box[0]
        return box[0]

    def register(self, combo: str, callback: Callable[[], None]) -> int:
        mods, vk = parse(combo)

        def do():
            hid = self._next_id
            self._next_id += 1
            if not user32.RegisterHotKey(None, hid, mods | MOD_NOREPEAT, vk):
                raise RuntimeError(f"O atalho {label(combo)} já está sendo usado por outro programa. Escolha outro.")
            self._callbacks[hid] = callback
            return hid

        hid = self._run(do)
        log.info("atalho %s registrado", combo)
        return hid

    def unregister(self, hid: int) -> None:
        def do():
            user32.UnregisterHotKey(None, hid)
            self._callbacks.pop(hid, None)

        try:
            self._run(do)
        except Exception:
            log.debug("unregister falhou", exc_info=True)

    def simulate(self, hid: int) -> None:
        """Para testes: entrega um WM_HOTKEY como se a combinação tivesse sido apertada."""
        self._ensure()
        user32.PostThreadMessageW(self._tid, WM_HOTKEY, hid, 0)


hotkeys = _Hotkeys()
