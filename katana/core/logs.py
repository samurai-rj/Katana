"""Log em arquivo (DATA\\logs\\katana.log, com rodízio) + captura de erros não tratados."""
from __future__ import annotations

import logging
import os
import sys
import threading
from logging.handlers import RotatingFileHandler

from . import paths

LOG_FILE = paths.LOGS / "katana.log"


def setup() -> None:
    paths.ensure_dirs()
    # com pythonw não existe console: print() e tracebacks não podem quebrar o app
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%d/%m %H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fh = RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    if sys.stderr and getattr(sys.stderr, "isatty", lambda: False)():
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)

    def hook(exc_type, exc, tb):
        logging.getLogger("katana").critical("erro não tratado", exc_info=(exc_type, exc, tb))

    def thread_hook(args):
        logging.getLogger("katana").critical(f"erro não tratado na thread {args.thread.name if args.thread else '?'}",
                                             exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = hook
    threading.excepthook = thread_hook
