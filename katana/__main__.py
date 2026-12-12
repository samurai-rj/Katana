import sys

# processos auxiliares (não abrem janela nem bandeja): python -m katana --worker replay
if len(sys.argv) > 2 and sys.argv[1] == "--worker" and sys.argv[2] == "replay":
    from katana.modules.replay.worker import main as worker_main
    worker_main()
    sys.exit(0)

from katana.app import main  # noqa: E402

sys.exit(main())
