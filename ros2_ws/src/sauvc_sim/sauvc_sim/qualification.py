"""Dipindah ke autonomy/auv_autonomy/qualification.py (kode kapal). Alias agar import lama tetap jalan."""
import sys
from auv_autonomy import qualification as _module
sys.modules[__name__] = _module
