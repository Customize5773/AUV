"""Aturan kontrol kapal dari deteksi kamera. Fungsi murni: deteksi masuk, perintah keluar.

Gate : terlihat -> maju, yaw mengikuti x_gate. Maju terus sampai gate tidak terlihat.
Suar : |x_suar| > deadband -> maju (suar lewat di samping);
       di dalam band       -> berhenti maju, sway menjauh sampai suar keluar band.
Gate dan suar diproses bersamaan. Tanpa target atau deteksi basi -> diam.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Detection:
    label: str      # 'gate' atau 'suar'
    x: float        # piksel dari tengah gambar, kanan positif
    width: float    # lebar gambar (piksel), untuk normalisasi yaw
    score: float = 1.


@dataclass(frozen=True)
class Params:
    deadband: float = 15.   # piksel; suar di dalam +-deadband dianggap menghalangi
    speed: float = .15      # maju, fraksi stick (0..1)
    shift: float = .15      # sway, fraksi stick
    gate_gain: float = .3   # yaw penuh saat gate di tepi gambar
    sway_dir: int = 0       # 0 = menjauh dari sisi suar; +1 paksa kanan; -1 paksa kiri
    max_age: float = .5     # detik; deteksi lebih tua -> diam


@dataclass(frozen=True)
class Command:
    forward: float = 0.     # + maju
    lateral: float = 0.     # + kanan
    yaw: float = 0.         # + putar kanan (searah jarum jam dari atas)


def nearest(detections, label):
    """Deteksi label dengan skor tertinggi, atau None."""
    found = [d for d in detections if d.label == label]
    return max(found, key=lambda d: d.score) if found else None


class Tracker:
    """Satu target per label yang diikuti antar-frame: pilih deteksi terdekat ke posisi sebelumnya.

    Target baru (atau setelah hilang > lost_s) = skor tertinggi. Lompatan > max_jump piksel ditolak
    sebagai deteksi palsu. ponytail: hanya posisi x; pakai ukuran box/verifier bukaan bila masih goyang.
    """
    def __init__(self, max_jump=150., lost_s=.5):
        self.max_jump, self.lost_s, self.last = max_jump, lost_s, {}  # label -> (x, waktu)

    def update(self, detections, now):
        kept = []
        for label in {d.label for d in detections} | set(self.last):
            found = [d for d in detections if d.label == label]
            prev = self.last.get(label)
            if prev and now - prev[1] > self.lost_s:
                prev = None
            if prev:
                found = [d for d in found if abs(d.x - prev[0]) <= self.max_jump]
            if found:
                pick = min(found, key=lambda d: abs(d.x - prev[0])) if prev else max(found, key=lambda d: d.score)
                self.last[label] = (pick.x, now)
                kept.append(pick)
            elif not prev:
                self.last.pop(label, None)
        return kept


def decide(detections, params=Params(), age=0.):
    if age > params.max_age:
        return Command()
    gate, suar = nearest(detections, 'gate'), nearest(detections, 'suar')
    forward = lateral = yaw = 0.
    if gate:
        forward = params.speed
        yaw = params.gate_gain * max(-1., min(1., gate.x / (gate.width / 2)))
    if suar:
        if abs(suar.x) > params.deadband:
            forward = params.speed
        else:  # suar di depan: berhenti maju, geser samping
            forward = 0.
            lateral = params.shift * (params.sway_dir or (-1 if suar.x >= 0 else 1))
    return Command(forward, lateral, yaw)
