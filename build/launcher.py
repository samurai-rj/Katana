"""Ponto de entrada do Katana.exe (o mesmo que `python -m katana`)."""
import sys

from katana.cli import entry

sys.exit(entry())
