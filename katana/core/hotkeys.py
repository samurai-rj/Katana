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

# A pessoa escolhe a combinação que quiser (a tela "grava" as teclas). Estas só servem de plano B quando o
# padrão já é de outro programa e a pessoa ainda não escolheu nada.
CHOICES = {
    "ctrl+alt+f10": "Ctrl + Alt + F10",
    "ctrl+alt+f9": "Ctrl + Alt + F9",
    "ctrl+alt+f12": "Ctrl + Alt + F12",
    "ctrl+alt+f11": "Ctrl + Alt + F11",
    "ctrl+shift+f9": "Ctrl + Shift + F9",
}
DEFAULT = "ctrl+alt+f10"

ORDER = ("ctrl", "alt", "shift", "win")
SPECIAL = {      # nome -> (código da tecla no Windows, como aparece na tela)
    "insert": (0x2D, "Insert"), "delete": (0x2E, "Delete"), "home": (0x24, "Home"), "end": (0x23, "End"),
    "pageup": (0x21, "Page Up"), "pagedown": (0x22, "Page Down"), "pause": (0x13, "Pause"),
    "scrolllock": (0x91, "Scroll Lock"), "space": (0x20, "Espaço"),
    "up": (0x26, "↑"), "down": (0x28, "↓"), "left": (0x25, "←"), "right": (0x27, "→"),
    "numadd": (0x6B, "Num +"), "numsub": (0x6D, "Num −"), "nummul": (0x6A, "Num *"), "numdiv": (0x6F, "Num /"),
    "numdot": (0x6E, "Num ,"),
}
for _i in range(10):
    SPECIAL[f"num{_i}"] = (0x60 + _i, f"Num {_i}")


def _key(part: str) -> tuple[int, str]:
    if len(part) == 1 and (part.isdigit() or "a" <= part <= "z"):
        return ord(part.upper()), part.upper()
    if part.startswith("f") and part[1:].isdigit() and 1 <= int(part[1:]) <= 24:
        return 0x70 + int(part[1:]) - 1, part.upper()          # VK_F1 = 0x70
    if part in SPECIAL:
        return SPECIAL[part]
    raise ValueError(f"tecla desconhecida: {part}")


def parse(combo: str) -> tuple[int, int]:
    mods, vk = 0, 0
    for part in combo.lower().split("+"):
        if part in MOD:
            mods |= MOD[part]
        else:
            vk = _key(part)[0]
    if not vk:
        raise ValueError("falta a tecla principal")
    return mods, vk


def normalize(combo: str) -> str:
    """Confere e põe na ordem padrão (ctrl+alt+shift+tecla). Levanta ValueError com texto para a pessoa."""
    parts = [x for x in str(combo).lower().replace(" ", "").split("+") if x]
    mods = [m for m in ORDER if m in parts]
    keys = [x for x in parts if x not in MOD]
    if len(keys) != 1:
        raise ValueError("Escolha uma combinação com uma tecla principal (ex.: Ctrl + Alt + F9)")
    key = keys[0]
    _key(key)
    if "win" in mods:
        raise ValueError("A tecla Windows é reservada pelo próprio Windows; use Ctrl, Alt ou Shift")
    fkey = key.startswith("f") and key[1:].isdigit()
    if mods == ["ctrl"] and len(key) == 1:
        raise ValueError("Ctrl + letra/número já é usado pelos programas (copiar, colar, salvar…); "
                         "use Ctrl + Alt ou Ctrl + Shift junto")
    if not mods and not fkey:
        raise ValueError("Use junto Ctrl, Alt ou Shift: sozinha, essa tecla pararia de funcionar nos outros programas")
    if mods == ["shift"] and not fkey:
        raise ValueError("Shift + essa tecla atrapalha digitar; use Ctrl ou Alt junto")
    return "+".join(mods + [key])


def label(combo: str) -> str:
    try:
        parts = combo.lower().split("+")
        return " + ".join(m.capitalize() if m in MOD else _key(m)[1] for m in parts)
    except Exception:
        return combo.upper()


def warning(combo: str) -> str:
    """Aviso (não bloqueia) para combinações que costumam dar dor de cabeça."""
    parts = combo.split("+")
    key = parts[-1]
    if "ctrl" in parts and "alt" in parts and len(key) == 1:
        return "Ctrl + Alt + letra/número é o mesmo que AltGr em teclados ABNT: pode atrapalhar digitar @, / e ?"
    if len(parts) == 1:
        return "Sem Ctrl/Alt, essa tecla deixa de funcionar nos jogos e outros programas enquanto o Katana estiver ligado"
    return ""


def taken_by(config, me: str, combo: str) -> str:
    """Nome do outro módulo do Katana que já usa essa combinação ("" se nenhum)."""
    defaults = {"replay": ("Replay de Áudio", DEFAULT), "clips": ("Clipes", "ctrl+alt+f9"),
                "fps_overlay": ("Overlay de FPS", "ctrl+alt+f11")}
    for mid, (name, dflt) in defaults.items():
        if mid == me:
            continue
        c = config.module(mid)
        if c.get("enabled") and c.get("hotkey", dflt) == combo:
            return name
    c = config.module("clips")
    if me != "clips" and c.get("enabled") and c.get("rec_hotkey", "ctrl+alt+f8") == combo:
        return "Clipes (gravação longa)"
    prof = config.module("audio_profiles")
    if prof.get("enabled") and prof.get("hotkeys") and combo.startswith("ctrl+alt+") and combo[9:].isdigit():
        return "Perfis de Áudio (Ctrl + Alt + número)"
    return ""


class _Hotkeys:
    """Uma thread com fila de mensagens do Windows. Registrar/desregistrar roda nela
    (o Windows exige que seja a mesma thread que recebe o WM_HOTKEY)."""

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._tid = 0
        self._ready = threading.Event()
        self._ops: queue.Queue = queue.Queue()
        self._callbacks: dict[int, Callable[[], None]] = {}
        self._keys: dict[int, tuple[int, int]] = {}
        self._suspended = False
        self._resume_at = 0.0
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
            if self._suspended:                       # escolhendo atalho na tela: só vale depois
                user32.UnregisterHotKey(None, hid)
            self._callbacks[hid] = callback
            self._keys[hid] = (mods, vk)
            return hid

        hid = self._run(do)
        log.info("atalho %s registrado", combo)
        return hid

    def unregister(self, hid: int) -> None:
        def do():
            user32.UnregisterHotKey(None, hid)
            self._callbacks.pop(hid, None)
            self._keys.pop(hid, None)

        try:
            self._run(do)
        except Exception:
            log.debug("unregister falhou", exc_info=True)

    def suspend(self, on: bool, max_secs: float = 30.0) -> None:
        """Enquanto a pessoa grava um atalho novo na tela, solta os atalhos do Katana (senão a combinação atual
        seria "comida" antes de chegar na janela). Volta sozinho depois de max_secs, por segurança."""
        import time

        def do():
            if on and not self._suspended:
                for hid in self._keys:
                    user32.UnregisterHotKey(None, hid)
            elif not on and self._suspended:
                for hid, (mods, vk) in self._keys.items():
                    if not user32.RegisterHotKey(None, hid, mods | MOD_NOREPEAT, vk):
                        log.warning("atalho %s não voltou (outro programa pegou)", hid)
            self._suspended = on

        self._run(do)
        if on:
            self._resume_at = time.monotonic() + max_secs
            at = self._resume_at

            def later():
                time.sleep(max_secs)
                if self._suspended and self._resume_at == at:
                    self.suspend(False)

            threading.Thread(target=later, name="hotkeys-resume", daemon=True).start()

    def simulate(self, hid: int) -> None:
        """Para testes: entrega um WM_HOTKEY como se a combinação tivesse sido apertada."""
        self._ensure()
        user32.PostThreadMessageW(self._tid, WM_HOTKEY, hid, 0)


hotkeys = _Hotkeys()
