"""Dipindah ke autonomy/auv_autonomy/arena_mission.py (kode kapal). Alias agar import lama tetap jalan."""
import sys
from auv_autonomy import arena_mission as _module
sys.modules[__name__] = _module
