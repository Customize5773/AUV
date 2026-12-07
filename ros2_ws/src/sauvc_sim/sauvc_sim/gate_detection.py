"""Dipindah ke autonomy/auv_autonomy/gate_detection.py (kode kapal). Alias agar import lama tetap jalan."""
import sys
from auv_autonomy import gate_detection as _module
sys.modules[__name__] = _module
