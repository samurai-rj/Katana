"""Avisos rápidos (balão da bandeja) para os módulos, sem eles conhecerem o App."""
from __future__ import annotations

import logging
from typing import Callable

log = logging.getLogger("katana.notify")
_fn: Callable[[str], None] | None = None


def set_handler(fn: Callable[[str], None]) -> None:
    global _fn
    _fn = fn


def show(text: str) -> None:
    if _fn is None:
        log.info("aviso: %s", text)
        return
    try:
        _fn(text)
    except Exception:
        log.debug("aviso falhou", exc_info=True)
