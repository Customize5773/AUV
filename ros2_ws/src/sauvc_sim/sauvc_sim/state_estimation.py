"""Dipindah ke autonomy/auv_autonomy/state_estimation.py (kode kapal). Alias agar import lama tetap jalan."""
import sys
from auv_autonomy import state_estimation as _module
sys.modules[__name__] = _module
