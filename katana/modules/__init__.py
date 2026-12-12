"""Lista de módulos do Katana, na ordem em que aparecem."""
import os

from .clean_mic import CleanMic
from .replay import Replay

ALL = [CleanMic, Replay]

if os.environ.get("KATANA_DEV") == "1":
    from .demo import Demo
    ALL.append(Demo)
