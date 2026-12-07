"""Fungsi geometri kecil yang dipakai misi dan simulator."""
import math


def wrap(angle):
    return math.atan2(math.sin(angle), math.cos(angle))


def floor_z_2026(x):
    """Dasar kolam latihan edisi 2026 (lereng simetris)."""
    return -1.2 - 0.032 * min(x, 25 - x)
