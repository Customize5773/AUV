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
    height: float = 0.  # tinggi kotak (piksel); isyarat dekat untuk FlareBumper (0 = tak diketahui)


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
                    prev = (Detection(label, x, pick.width, pick.score, pick.height), now)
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


def wrap(d):
    return (d + 180) % 360 - 180


def turn_step(start, degrees, done, heading, deadband=3.):
    """Putar searah jarum jam `degrees` dari `start` lewat target per 90° (jalur terpendek selalu ke kanan).
    Kembalikan (target, done, selesai)."""
    target = (start + min(degrees, done + 90)) % 360
    err = abs(wrap(target - heading))
    if done + 90 < degrees and err < 20:      # lanjut ke target berikutnya sebelum berhenti: tetap ke kanan
        done += 90
        target = (start + min(degrees, done + 90)) % 360
        err = abs(wrap(target - heading))
    return target, done, done + 90 >= degrees and err <= deadband


class Qualifier:
    """Kualifikasi SAUVC: lewati gate, U-turn 180° searah jarum jam, lewati gate lagi, berhenti (tanpa naik ke permukaan).

    CRUISE  : gate belum terlihat -> maju, yaw 0 (ArduSub ALT_HOLD menahan heading, sama seperti joystick QGC).
    FOLLOW  : gate terlihat -> decide() (maju + yaw ke gate).
              Hilang > lost_s setelah terlihat >= min_seen_s -> dianggap di bawah/di samping kapal -> PASS.
    PASS    : maju lurus pass_s detik agar bagian belakang kapal melewati garis gate.
    TURN    : U-turn (lintasan pergi + 180°), lalu CRUISE lagi untuk lintasan balik.
    DONE    : netral setelah lewat kedua. ABORT: satu lintasan > leg_s atau putar > turn_s -> netral.
    step() mengembalikan (Command, heading_target): heading_target hanya saat TURN; selain itu None = stick saja
    (loop heading Jetson di atas heading-hold ArduSub bisa berosilasi).
    """
    def __init__(self, params=Params(), pass_s=4., lost_s=1., min_seen_s=1., leg_s=90., turn_s=25.):
        self.p, self.pass_s, self.lost_s, self.min_seen_s, self.leg_s, self.turn_s = params, pass_s, lost_s, min_seen_s, leg_s, turn_s
        self.state, self.leg, self.since, self.passes = 'CRUISE', None, None, 0
        self.seen_since = self.last_seen = None
        self.turn_done = 0.

    def change(self, state, now):
        self.state, self.since = state, now

    def step(self, detections, age, heading, now):
        if self.since is None:
            self.since, self.leg = now, heading
        if self.state in ('DONE', 'ABORT'):
            return Command(), None
        gate = nearest(detections, 'gate') if age <= self.p.max_age else None
        cruise = Command(forward=self.p.speed)
        if self.state in ('CRUISE', 'FOLLOW') and now - self.since > self.leg_s:
            self.change('ABORT', now); return Command(), None
        if self.state == 'CRUISE':
            if gate:
                self.seen_since = self.last_seen = now; self.state = 'FOLLOW'  # since tetap: timeout per lintasan
                return decide([gate], self.p), None
            return cruise, None
        if self.state == 'FOLLOW':
            if gate:
                self.last_seen = now
                return decide([gate], self.p), None
            if now - self.last_seen <= self.lost_s:  # hilang sebentar: lurus (yaw 0)
                return cruise, None
            if self.last_seen - self.seen_since >= self.min_seen_s:
                self.passes += 1; self.change('PASS', now)
                return cruise, None
            self.state = 'CRUISE'  # kedipan palsu: lanjut cari
            return cruise, None
        if self.state == 'PASS':
            if now - self.since < self.pass_s:
                return cruise, None
            if self.passes >= 2:
                self.change('DONE', now); return Command(), None
            self.turn_done, self.leg = 0., heading; self.change('TURN', now)  # U-turn dari heading saat ini
        if self.state == 'TURN':
            if heading is None or now - self.since > self.turn_s:
                self.change('ABORT', now); return Command(), None
            target, self.turn_done, finished = turn_step(self.leg, 180, self.turn_done, heading)
            if finished:
                self.leg = (self.leg + 180) % 360; self.change('CRUISE', now)
                return Command(), None
            return Command(), target
        return Command(), None


class FlareBumper:
    """Final: tabrak flare berurutan hanya dari bearing kamera (tanpa peta XY/DVL; sim 2 Jan: peta meleset 0,4 m).

    SEARCH  : flare belum terlihat -> putar kanan pelan. > search_s -> ABORT.
    APPROACH: yaw mengikuti bearing; maju hanya bila flare dekat tengah (|x| < w/4).
              Hilang > lost_s: kotak terakhir tinggi >= near*lebar gambar -> RAM (tiang sudah di depan hidung,
              keluar FOV), kecil -> SEARCH lagi (hilang karena jauh/keruh).
    RAM     : maju ram_s detik, tetap mengikuti bearing bila terlihat lagi.
    BACK    : mundur back_s detik, lalu flare berikutnya. Semua selesai -> DONE.
    Tak ada sensor "bola jatuh": RAM = percobaan tabrak, bukan bukti flare jatuh.
    """
    def __init__(self, order, speed=.15, gain=.3, near=.25, lost_s=.5, ram_s=3., back_s=3., search_s=60., search_yaw=.15):  # satu putaran penuh di laju putar kasar 60°/s penuh
        self.order, self.speed, self.gain, self.near, self.lost_s = list(order), speed, gain, near, lost_s
        self.ram_s, self.back_s, self.search_s, self.search_yaw = ram_s, back_s, search_s, search_yaw
        self.state, self.passes, self.since, self.last = 'SEARCH', 0, None, None  # passes = flare yang sudah ditabrak

    def change(self, state, now):
        self.state, self.since = state, now

    def steer(self, d, forward):
        return Command(forward=forward, yaw=self.gain * max(-1., min(1., -d.x / (d.width / 2))))  # x<0 (kanan) -> yaw +

    def step(self, detections, age, heading, now):
        if self.since is None:
            self.since = now
        if self.state in ('DONE', 'ABORT'):
            return Command(), None
        label = self.order[self.passes]
        d = nearest(detections, label) if age <= .5 else None
        if d:
            self.last = (d, now)
        if self.state == 'SEARCH':
            if d:
                self.change('APPROACH', now)
            elif now - self.since > self.search_s:
                self.change('ABORT', now); return Command(), None
            else:
                return Command(yaw=self.search_yaw), None
        if self.state == 'APPROACH':
            if d:
                return self.steer(d, self.speed if abs(d.x) < d.width / 4 else 0.), None
            seen, t = self.last
            if now - t <= self.lost_s:
                return Command(forward=self.speed), None
            if seen.height >= self.near * seen.width:
                self.change('RAM', now)
            else:
                self.change('SEARCH', now); return Command(), None
        if self.state == 'RAM':
            if now - self.since < self.ram_s:
                return self.steer(d, self.speed) if d else Command(forward=self.speed), None
            self.change('BACK', now)
        if self.state == 'BACK':
            if now - self.since < self.back_s:
                return Command(forward=-self.speed), None
            self.passes += 1
            self.change('DONE' if self.passes >= len(self.order) else 'SEARCH', now)
        return Command(), None
