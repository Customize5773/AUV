"""Kamera DWE + YOLOv8n TensorRT -> daftar Detection berlabel 'gate'/'suar'.

Memakai ulang jalur yang sudah terbukti di vision-test/jetson/live_camera.py (engine, cek provenance,
V4L2 MJPG 1920x1080). Hanya jalan di Jetson (CUDA). Model saat ini hanya kelas gate_frame;
kelas suar menunggu model baru: tambahkan ke LABELS.
"""
import json
import sys
import time
from pathlib import Path

from .control import Detection

VISION = Path(__file__).resolve().parents[2] / 'vision-test'
LABELS = {'gate_frame': 'gate'}  # nama kelas model -> label kontrol; tambah mis. 'flare': 'suar'
WIDTH, HEIGHT = 1920, 1080


def to_detections(raw, label='gate', width=WIDTH):
    """raw: dict bbox [x1,y1,x2,y2] piksel + score (format project_boxes) -> Detection."""
    return [Detection(label, (d['bbox'][0] + d['bbox'][2]) / 2 - width / 2, width, d['score']) for d in raw]


class YoloDetector:
    def __init__(self, camera, model='yolov8n'):
        sys.path[:0] = [str(VISION / 'jetson'), str(VISION / 'benchmark')]
        import cv2
        from benchmark_device import sha
        from vision_preprocessing import make_predictor
        weights = VISION / f'reports/jetson-export-{model}-160-fp16-v1/best.engine'
        if sha(weights) != json.loads(weights.with_suffix('.engine.json').read_text())['engine_sha256']:
            raise ValueError('engine tidak cocok dengan provenance')
        self.threshold = json.loads((VISION / f'reports/{model}-render-validation-v1/threshold-selection.json')
                                    .read_text())['selected']['threshold']
        self.predict = make_predictor(weights, device='0')
        self.cap = cv2.VideoCapture(camera, cv2.CAP_V4L2)
        self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # ponytail: tanpa thread capture; pakai thread bila frame tertinggal

    def read(self):
        """(detections, waktu frame monotonic). Frame gagal -> ([], 0) sehingga kontrol melihatnya basi."""
        ok, image = self.cap.read()
        if not ok or image.shape != (HEIGHT, WIDTH, 3):
            return [], 0.
        stamp = time.monotonic()
        raw = [d for d in self.predict(image) if d['score'] >= self.threshold]
        return to_detections(raw, LABELS['gate_frame']), stamp

    def close(self):
        self.cap.release()
