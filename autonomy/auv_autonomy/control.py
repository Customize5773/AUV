"""Aturan kontrol kapal dari deteksi kamera. Fungsi murni: deteksi masuk, perintah keluar.

Konvensi x: KANAN NEGATIF, kiri positif. yaw + = putar kanan, lateral + = geser kanan.
Gate : terlihat -> maju, yaw mengikuti gate (gate kanan, x<0 -> putar kanan). Maju terus sampai gate tidak terlihat.
Suar : |x_suar| > deadband -> maju (suar lewat di samping);
       di dalam band       -> berhenti maju, sway menjauh sampai suar keluar band.
Gate dan suar diproses bersamaan. Tanpa target atau deteksi basi -> diam.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Detection:
    label: str      # 'gate' atau 'suar'
    x: float        # piksel dari tengah gambar: KANAN NEGATIF, kiri positif (konvensi tim 10 Des)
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
    """Satu target per label, stabil antar-frame.

    Kunci   : hanya dari deteksi terverifikasi (`verified`), skor tertinggi.
    Ikuti   : setelah terkunci, ikuti deteksi mentah terdekat (`candidates`, mis. semua kotak YOLO)
              dalam max_jump piksel; tidak perlu lolos verifier tiap frame.
    Tahan   : target hilang <= hold_s -> posisi terakhir dipakai (tanpa kedip maju/berhenti).
    Halus   : x dihaluskan (EMA, alpha) agar yaw tidak bergetar.
    Lepas   : hilang > hold_s -> buka kunci; kunci ulang butuh deteksi terverifikasi lagi.
    """
    def __init__(self, max_jump=150., hold_s=.5, alpha=.4):
        self.max_jump, self.hold_s, self.alpha = max_jump, hold_s, alpha
        self.last = {}  # label -> (Detection terhalus, waktu terakhir terlihat)

    def update(self, verified, now, candidates=None):
        candidates = verified if candidates is None else candidates
        kept = []
        for label in {d.label for d in verified} | set(self.last):
            prev = self.last.get(label)
            if prev and now - prev[1] > self.hold_s:
                del self.last[label]
                prev = None
            if prev:
                near = [d for d in candidates + verified if d.label == label and abs(d.x - prev[0].x) <= self.max_jump]
                if near:
                    pick = min(near, key=lambda d: abs(d.x - prev[0].x))
                    x = prev[0].x + self.alpha * (pick.x - prev[0].x)
                    prev = (Detection(label, x, pick.width, pick.score), now)
                    self.last[label] = prev
                kept.append(prev[0])  # tidak terlihat sebentar: tahan posisi terakhir
            else:
                found = [d for d in verified if d.label == label]
                if found:
                    pick = max(found, key=lambda d: d.score)
                    self.last[label] = (pick, now)
                    kept.append(pick)
        return kept


def decide(detections, params=Params(), age=0.):
    if age > params.max_age:
        return Command()
    gate, suar = nearest(detections, 'gate'), nearest(detections, 'suar')
    forward = lateral = yaw = 0.
    if gate:
        forward = params.speed
        yaw = params.gate_gain * max(-1., min(1., -gate.x / (gate.width / 2)))  # gate kanan (x<0) -> putar kanan (yaw +)
    if suar:
        if abs(suar.x) > params.deadband:
            forward = params.speed
        else:  # suar di depan: berhenti maju, geser samping
            forward = 0.
            lateral = params.shift * (params.sway_dir or (1 if suar.x >= 0 else -1))  # suar kiri (x>=0) -> geser kanan
    return Command(forward, lateral, yaw)
