"""Dipindah ke autonomy/auv_autonomy/object_detection.py (kode kapal). Alias agar import lama tetap jalan."""
import sys
from auv_autonomy import object_detection as _module
sys.modules[__name__] = _module
