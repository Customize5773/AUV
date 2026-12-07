"""Dipindah ke autonomy/auv_autonomy/vehicle_geometry.py (kode kapal). Alias agar import lama tetap jalan."""
import sys
from auv_autonomy import vehicle_geometry as _module
sys.modules[__name__] = _module
