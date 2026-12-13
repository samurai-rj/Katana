"""Lista de módulos do Katana, na ordem em que aparecem."""
import os

from .audio_profiles import AudioProfiles
from .clean_mic import CleanMic
from .clips import Clips
from .fps_overlay import FpsOverlay
from .replay import Replay

ALL = [CleanMic, Replay, Clips, AudioProfiles, FpsOverlay]

if os.environ.get("KATANA_DEV") == "1":
    from .demo import Demo
    ALL.append(Demo)
