"""Dipindah ke autonomy/auv_autonomy/tracking.py (kode kapal). Alias agar import lama tetap jalan."""
import sys
from auv_autonomy import tracking as _module
sys.modules[__name__] = _module
