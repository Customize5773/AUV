"""Dipindah ke autonomy/auv_autonomy/rules2027.py (kode kapal). Alias agar import lama tetap jalan."""
import sys
from auv_autonomy import rules2027 as _module
sys.modules[__name__] = _module
