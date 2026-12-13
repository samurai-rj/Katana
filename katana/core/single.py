"""Uma instância só. Abrir o Katana de novo só traz a janela da primeira para a frente."""
from __future__ import annotations

import os
import threading
from typing import Callable

import win32api
import win32event
import winerror

# KATANA_INSTANCE: os testes rodam com outro nome para não esbarrar no Katana que você deixou aberto
_SUFFIX = os.environ.get("KATANA_INSTANCE", "")
MUTEX = "Local\\KatanaApp" + _SUFFIX
SHOW_EVENT = "Local\\KatanaShow" + _SUFFIX

_handles: list = []  # mantém os handles vivos enquanto o app roda


def acquire() -> bool:
    """True = somos a primeira instância. False = já tem uma; ela foi avisada para aparecer."""
    mutex = win32event.CreateMutex(None, False, MUTEX)
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        try:
            ev = win32event.OpenEvent(win32event.EVENT_MODIFY_STATE, False, SHOW_EVENT)
            win32event.SetEvent(ev)
        except Exception:
            pass
        return False
    _handles.append(mutex)
    _handles.append(win32event.CreateEvent(None, False, False, SHOW_EVENT))  # auto-reset
    return True


def release() -> None:
    """Solta o "estou aberto" (o instalador da atualização recusa instalar enquanto ele existe)."""
    while _handles:
        try:
            win32api.CloseHandle(_handles.pop())
        except Exception:
            pass


def on_show_request(callback: Callable[[], None]) -> None:
    """Chama callback sempre que outra instância pedir para mostrar a janela."""
    if len(_handles) < 2:
        return
    ev = _handles[1]

    def loop():
        while True:
            if win32event.WaitForSingleObject(ev, win32event.INFINITE) == win32event.WAIT_OBJECT_0:
                callback()

    threading.Thread(target=loop, name="show-request", daemon=True).start()
