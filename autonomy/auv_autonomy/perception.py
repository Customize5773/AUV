"""Kamera DWE + YOLOv8n TensorRT -> daftar Detection berlabel 'gate'/'suar'.

Memakai ulang jalur yang sudah terbukti di vision-test/jetson/live_camera.py (engine, cek provenance,
V4L2 MJPG 1920x1080). Hanya jalan di Jetson (CUDA). Model saat ini hanya kelas gate_frame;
kelas suar menunggu model baru: tambahkan ke LABELS.
"""
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

from .control import Detection

VISION = Path(__file__).resolve().parents[2] / 'vision-test'
# nama kelas model -> label kontrol. Suar kualifikasi = flare oranye; kelas ARENA lain memakai namanya sendiri.
LABELS = {'gate_frame': 'gate', 'orange_flare': 'suar'}
WIDTH, HEIGHT = 1920, 1080


def to_detections(raw, label='gate', width=WIDTH):
    """raw: dict bbox [x1,y1,x2,y2] piksel + score (format project_boxes) -> Detection.
    label: str untuk semua kotak, atau dict class_id -> label."""
    name = (lambda d: label[d['class_id']]) if isinstance(label, dict) else (lambda d: label)
    return [Detection(name(d), width / 2 - (d['bbox'][0] + d['bbox'][2]) / 2, width, d['score'], d['bbox'][3] - d['bbox'][1])
            for d in raw]


POST_HSV_LOW = (5, 40, 35)   # kolam 29 Des: oranye tiang di air S median ~90 (10 %: 66); darat S >= 90
POST_HSV_HIGH = (35, 255, 255)


def find_post_pair(crop, min_len=.3, max_tilt=30., min_aspect=4., faint=6):
    """Pasangan tiang oranye di potongan kotak YOLO. Tiang = komponen oranye memanjang (panjang >= min_len
    tinggi potongan, >= min_aspect x tebalnya) yang miring <= max_tilt derajat dari vertikal: di kolam tiang
    tampak miring/melengkung (fisheye), proyeksi kolom lama gagal (29 Des: 214/349 frame ditolak).
    Kaki diagonal (~60 derajat) dan benda oranye gemuk tersaring. Hasil: [dict(u_left_inner, u_right_inner)]
    dinilai di baris tengah tumpang-tindih kedua tiang, atau []."""
    import cv2
    import numpy as np
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    pairs = _post_pair(cv2.inRange(hsv, POST_HSV_LOW, POST_HSV_HIGH), hsv, min_len, max_tilt, min_aspect)
    if pairs or not faint:
        return pairs
    # gate jauh di kolam (29 Des): tiang 3-6 px, S 13-57 (warna tertutup air), mask HSV kosong. Lab a tiang
    # tetap ~10-20 di atas air di baris yang sama: tiang = lebih merah dari latar kiri-kanannya.
    a = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB)[:, :, 1].astype(np.int16)
    bg = cv2.blur(a, (61, 1))
    pairs = _post_pair(((a - bg >= faint) & (a >= 118)).astype(np.uint8) * 255, hsv, min_len, max_tilt, min_aspect)
    for p in pairs:
        p['faint'] = True
    return pairs


def _post_pair(mask, hsv, min_len, max_tilt, min_aspect):
    import cv2
    import numpy as np
    h = mask.shape[0]
    # buang yang mendatar (kaki tiang, tepi garis lantai): di kolam menyatu dengan tiang jadi satu komponen
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 21)))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 15)))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    posts = []
    for i in range(1, count):
        if stats[i, cv2.CC_STAT_HEIGHT] < min_len * h:
            continue
        ys, xs = np.nonzero(labels[stats[i, 1]:stats[i, 1] + stats[i, 3], stats[i, 0]:stats[i, 0] + stats[i, 2]] == i)
        ys, xs = ys + stats[i, 1], xs + stats[i, 0]
        slope, x0 = np.polyfit(ys, xs, 1)  # x = slope*y + x0 (tiang hampir vertikal: aman)
        length = (ys.max() - ys.min()) * np.hypot(1, slope)
        thick = len(xs) / max(1., length)
        if np.degrees(np.arctan(abs(slope))) > max_tilt or length < min_aspect * thick:
            continue
        sat, val = np.median(hsv[ys, xs], axis=0)[1:]
        posts.append((slope, x0, int(ys.min()), int(ys.max()), thick, sat, val, (int(xs.min()), int(xs.max()))))
    best = None
    for a in range(len(posts)):
        for b in range(a + 1, len(posts)):
            p, q = posts[a], posts[b]
            top, bottom = max(p[2], q[2]), min(p[3], q[3])
            if bottom - top < .5 * min(p[3] - p[2], q[3] - q[2]):
                continue
            v = (top + bottom) / 2
            (lx, l), (rx, r) = sorted([(p[0] * v + p[1], p), (q[0] * v + q[1], q)])
            left, right = lx + l[4] / 2, rx - r[4] / 2
            if right - left < 4 * max(l[4], r[4]):
                continue
            score = (bottom - top) + (right - left)  # tiang terpanjang dan bukaan terlebar
            if best is None or score > best[0]:
                best = (score, left, right, l, r)
    if best is None:
        return []
    _, left, right, l, r = best
    # box: amplop kedua tiang (untuk label otomatis; kaki sudah dibuang opening)
    box = [min(l[7][0], r[7][0]), min(l[2], r[2]), max(l[7][1], r[7][1]) + 1, max(l[3], r[3]) + 1]
    return [dict(u_left_inner=left, u_right_inner=right, colours=[(l[5], l[6]), (r[5], r[6])], box=box)]


def colour_ok(sat, val, min_sat=52, min_val=110):  # 52: mkv asli di Jetson S tiang median 57 (10 %: 51); 50 = close-up nat dinding lolos
    """Median S/V piksel satu tiang (find_post_pair); ambang sama dengan post_colour_ok."""
    return sat >= min_sat and val >= min_val


def post_colour_ok(crop, u, side, min_sat=52, min_val=110, strip=14):
    """Median S dan V piksel oranye di strip tiang (side -1 = kiri dari u, +1 = kanan dari u), kamera kapal.
    Tiang: darat 16 Des S~150 V~175; kolam 29 Des S~90 (10 %: 66) V~190 (10 %: 153).
    Lengan/kulit dalam bayangan (16 Des) S~100 V~85: dulu ditolak lewat S >= 120, kini lewat V
    (S kolam lebih rendah dari kulit). Video HP (V~95) tidak lagi lolos: hanya untuk kamera kapal."""
    import cv2
    import numpy as np
    band = crop[:, max(0, u - strip):u] if side < 0 else crop[:, u:u + strip]
    if not band.size:
        return False
    hsv = cv2.cvtColor(band, cv2.COLOR_BGR2HSV).reshape(-1, 3)
    hsv = hsv[(hsv[:, 0] >= POST_HSV_LOW[0]) & (hsv[:, 0] <= POST_HSV_HIGH[0]) & (hsv[:, 1] >= POST_HSV_LOW[1]) & (hsv[:, 2] >= POST_HSV_LOW[2])]
    return len(hsv) > 0 and np.median(hsv[:, 1]) >= min_sat and np.median(hsv[:, 2]) >= min_val


def verify_in_box(image, raw, detect_gate, margin=.1, min_span=.4, edge=.2):
    """Cari pasangan tiang oranye di potongan tiap kotak (bukan seluruh gambar, agar benda oranye lain
    tidak mengalahkan gate). Lolos bila bukaan tiang >= min_span lebar kotak dan kedua tiang oranye jenuh
    (bukan kulit/benda kusam). target_u = tengah bukaan."""
    h, w = image.shape[:2]
    out = []
    for d in raw:
        x1, y1, x2, y2 = d['bbox']
        mx, my = (x2 - x1) * margin, (y2 - y1) * margin
        cx1, cy1, cx2, cy2 = int(max(0, x1 - mx)), int(max(0, y1 - my)), int(min(w, x2 + mx)), int(min(h, y2 + my))
        row = {**d, 'alignment_valid': False, 'target_u': None, 'alignment_reason': 'no_post_pair_in_box'}
        pairs = detect_gate(image[cy1:cy2, cx1:cx2]) if cx2 - cx1 > 20 and cy2 - cy1 > 20 else []
        if pairs:
            left, right = pairs[0]['u_left_inner'] + cx1, pairs[0]['u_right_inner'] + cx1
            if right - left < min_span * (x2 - x1):
                row['alignment_reason'] = 'opening_too_narrow'
            elif pairs[0].get('faint') and max(left - x1, x2 - right) > edge * (x2 - x1):
                row['alignment_reason'] = 'faint_posts_not_at_box_edges'  # tiang + kaki perenang, bukan gate
            elif not pairs[0].get('faint') and not (all(colour_ok(*c) for c in pairs[0]['colours']) if 'colours' in pairs[0] else
                      post_colour_ok(image, int(left), -1) and post_colour_ok(image, int(right), +1)):
                row['alignment_reason'] = 'post_colour_dull'
            else:
                row.update(alignment_valid=True, target_u=(left + right) / 2, alignment_reason='post_pair_in_box')
        out.append(row)
    return out


class YoloDetector:
    def __init__(self, camera, model='yolov8n', verify=True, engine=None, threshold=.25):
        """engine: folder export arena (export_yolo.py --weights), multi-kelas; threshold hanya dipakai untuk engine."""
        sys.path[:0] = [str(VISION / 'jetson'), str(VISION / 'benchmark')]
        import cv2
        from benchmark_device import sha
        from vision_preprocessing import make_predictor
        self.verify = None
        if verify:  # dua tiang oranye vertikal harus ada DI DALAM kotak (find_post_pair; tiang boleh miring di kolam)
            self.verify = lambda image, raw: verify_in_box(image, raw, find_post_pair)
        weights = Path(engine).expanduser() / 'best.engine' if engine else VISION / f'reports/jetson-export-{model}-160-fp16-v1/best.engine'
        info = json.loads(weights.with_suffix('.engine.json').read_text())
        if sha(weights) != info['engine_sha256']:
            raise ValueError('engine tidak cocok dengan provenance')
        names = {int(k): v for k, v in info.get('names', {0: 'gate_frame'}).items()}
        self.labels = {k: LABELS.get(v, v) for k, v in names.items()}
        if engine:  # ponytail: ambang tetap, belum dipilih dari validasi seperti model gate; pilih dari video kolam
            self.threshold = threshold
        else:
            self.threshold = json.loads((VISION / f'reports/{model}-render-validation-v1/threshold-selection.json')
                                        .read_text())['selected']['threshold']
        # names hanya untuk model arena: vision_preprocessing lama (tanpa bundel arena) tidak mengenalnya.
        extra = {'names': names} if engine else {}
        self.predict = make_predictor(weights, device='0', input_size=info['input_size'], **extra)
        self.file = not str(camera).startswith('/dev/')  # file video (mis. logs/video/*.mkv): uji tanpa kamera
        self.cap = cv2.VideoCapture(camera) if self.file else cv2.VideoCapture(camera, cv2.CAP_V4L2)
        if not self.cap.isOpened():
            raise RuntimeError(f'kamera {camera!r} tidak bisa dibuka (dipakai proses lain? cek: fuser /dev/video0)')
        self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)
        self.cap.set(cv2.CAP_PROP_FPS, 30)
        # BUFFERSIZE 1 membuat kamera turun ke 15 fps (17 Des); buffer bawaan + thread = selalu frame terbaru di 30 fps.
        # exposure_dynamic_framerate=1 membuat kamera turun fps saat redup; matikan (gambar redup sedikit lebih gelap).
        if not self.file: subprocess.run(['v4l2-ctl', '-d', str(camera), '-c', 'exposure_dynamic_framerate=0'], capture_output=True)
        self.latest, self.fresh, self.running = (None, 0.), threading.Event(), True
        self.grabber = threading.Thread(target=self._grab, daemon=True)
        self.grabber.start()

    def _grab(self):
        import cv2
        while self.running:
            ok, image = self.cap.read()
            if self.file:  # putar seperti kamera: 30 fps, ukuran kamera; habis = berhenti (frame basi)
                if not ok: self.running = False; break
                image = cv2.resize(image, (WIDTH, HEIGHT)); time.sleep(1 / 30)
            self.latest = (image, time.monotonic()) if ok else (None, 0.)
            self.fresh.set()

    def read(self):
        """(detections, waktu frame monotonic). Frame gagal -> ([], 0) sehingga kontrol melihatnya basi."""
        if not self.fresh.wait(.5):  # tunggu frame baru, jangan proses frame yang sama dua kali
            return [], 0.
        self.fresh.clear()
        image, stamp = self.latest
        if image is None or image.shape != (HEIGHT, WIDTH, 3):
            return [], 0.
        raw = [d for d in self.predict(image) if d['score'] >= self.threshold]
        self.image, self.boxes, self.rejected = image, raw, []  # untuk viewer/log
        self.candidates = None
        if self.verify:
            gates = [d for d in raw if self.labels[d['class_id']] == 'gate']
            others = to_detections([d for d in raw if self.labels[d['class_id']] != 'gate'], self.labels)
            checked = self.verify(image, gates)
            ok = [d for d in checked if d['alignment_valid']]
            self.rejected = [d.get('alignment_reason', '?') for d in checked if not d['alignment_valid']]
            self.candidates = to_detections(raw, self.labels)  # semua kotak, untuk mengikuti target terkunci
            # x = tengah bukaan gate dari verifier, lebih tepat dari tengah kotak
            return [Detection('gate', WIDTH / 2 - d['target_u'], WIDTH, d['score']) for d in ok] + others, stamp
        return to_detections(raw, self.labels), stamp

    def jpeg(self, followed=(), scale=.5):
        """annotate() sebagai JPEG kecil untuk viewer."""
        import cv2
        return cv2.imencode('.jpg', self.annotate(followed, scale), [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes()

    def annotate(self, followed=(), scale=.5, text=''):
        """Frame terakhir + kotak deteksi (abu-abu), target yang diikuti (hijau) dan teks (mis. perintah), diperkecil."""
        import cv2
        img = self.image.copy()
        for d in self.boxes:
            x1, y1, x2, y2 = map(int, d['bbox'])
            cv2.rectangle(img, (x1, y1), (x2, y2), (160, 160, 160), 2)
        for d in followed:
            cx = int(WIDTH / 2 - d.x)
            cv2.line(img, (cx, 0), (cx, HEIGHT), (0, 255, 0), 4)
            cv2.putText(img, f'{d.label} {d.x:+.0f}', (cx + 8, 60), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 255, 0), 4)
        cv2.line(img, (WIDTH // 2, 0), (WIDTH // 2, HEIGHT), (255, 255, 255), 1)
        img = cv2.resize(img, None, fx=scale, fy=scale)
        if text:
            cv2.putText(img, text, (10, img.shape[0] - 15), cv2.FONT_HERSHEY_SIMPLEX, .6, (0, 0, 0), 4)
            cv2.putText(img, text, (10, img.shape[0] - 15), cv2.FONT_HERSHEY_SIMPLEX, .6, (255, 255, 255), 1)
        return img

    def close(self):
        self.running = False
        self.grabber.join(1)
        self.cap.release()
