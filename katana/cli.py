"""Linha de comando: decide se roda o app, um processo auxiliar ou o autoteste."""
from __future__ import annotations

import sys


def entry() -> int:
    argv = sys.argv[1:]
    # processos auxiliares (não abrem janela nem bandeja): Katana.exe --worker replay
    if len(argv) > 1 and argv[0] == "--worker" and argv[1] == "replay":
        from .modules.replay.worker import main as worker_main
        worker_main()
        return 0
    if len(argv) > 1 and argv[0] == "--worker" and argv[1] == "audiodev":
        from .modules.audio_profiles.devworker import main as dev_main
        dev_main()
        return 0
    # autoteste do programa empacotado: Katana.exe --selftest resultado.json
    if len(argv) > 1 and argv[0] == "--selftest":
        from .selftest import run
        return run(argv[1])
    from .app import main
    return main()
