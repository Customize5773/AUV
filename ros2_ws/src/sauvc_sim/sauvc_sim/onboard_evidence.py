"""Bukti kemajuan misi yang dihitung di kapal dari pose estimasi dan geometri lomba.

Menggantikan field referee simulator yang bisa diturunkan tanpa sensor tambahan.
Field yang masih butuh sensor ada di SIM_ORACLE_FIELDS.
"""
from sauvc_sim.vehicle_geometry import envelope
from sauvc_sim.rules2027 import TARGET

# ponytail: di simulator field ini masih diisi referee (oracle), di kapal belum ada sumbernya.
# Ganti per field dengan bukti kamera/sensor gripper saat sensornya diputuskan.
SIM_ORACLE_FIELDS = ('fallen_flares', 'payload_in_blue', 'payload_in_pinger',
                     'payload_acquired', 'payload_grasped', 'payload_retrieved',
                     'magnet_attached', 'winch_length')  # kapal asli: sensor hall magnet + encoder winch

GATE_HALF_OPENING = .75   # setengah lebar bukaan gate, m (sama dengan referee)
PLANE_MARGIN = .025       # tebal bidang gate, m


class GateCrossing:
    """Pelintasan penuh badan melewati bidang gate x = gate[0].

    Sah jika badan sempat memotong bidang di dalam bukaan, lalu seluruh badan
    berada di sisi tujuan. Posisi gate dari persepsi, bukan dari referee.
    """

    def __init__(self, depth_window):
        self.depth_window = depth_window   # (z_bawah, z_atas) bukaan gate
        self.opening_seen = False

    def update(self, pose, gate, forward=True):
        if gate is None:
            return False
        lo, hi, _, _, zl, zh = envelope(pose)
        gx, gy = gate[0], gate[1]
        if (lo <= gx + PLANE_MARGIN and hi >= gx - PLANE_MARGIN and abs(pose[1] - gy) < GATE_HALF_OPENING
                and zl > self.depth_window[0] and zh < self.depth_window[1]):
            self.opening_seen = True
        past = lo > gx + PLANE_MARGIN if forward else hi < gx - PLANE_MARGIN
        return self.opening_seen and past


def outside_target_zone(pose):
    """Seluruh badan di luar target zone 2027 (frame lokal U, V)."""
    lo, hi, yl, yh, _, _ = envelope(pose)
    a, b, c, d = TARGET
    return hi < a or lo > b or yh < c or yl > d
