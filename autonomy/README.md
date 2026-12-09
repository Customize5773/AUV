# autonomy: kode kapal (Jetson)

Arsitektur baru (10 Des 2026). Kode lama (arena, kualifikasi, video, estimator, dll.) dipindah ke
`ros2_ws/src/sauvc_sim/sauvc_sim/` dan hanya dipakai simulator.

```text
kamera exploreHD --> perception.py --> control.py --> pixhawk_link.py --> Pixhawk (ArduSub MANUAL)
                     YOLOv8n TensorRT    decide()       MANUAL_CONTROL 10 Hz   mixer -> 7 motor
                     label gate / suar   aturan di bawah
```

| File | Isi |
|---|---|
| `auv_autonomy/perception.py` | Kamera + YOLOv8n → `Detection(label, x)`; `x` = piksel dari tengah gambar, **kanan negatif**, kiri positif. Peta kelas model → label di `LABELS` |
| `auv_autonomy/control.py` | Aturan kontrol, fungsi murni `decide(detections, params, age)` |
| `auv_autonomy/pixhawk_link.py` | Arm/disarm, heartbeat, `MANUAL_CONTROL`, batas stick ±300/1000. Juga dipakai `tools/motion_bench.py` |
| `run.py` | Loop utama |
| `tests/test_control.py` | Tes aturan |

## Aturan

| Terlihat | Maju | Sway | Yaw |
|---|---|---|---|
| gate | `speed` | 0 | `−gate_gain × x_gate / (lebar/2)`: gate kanan (x<0) → putar kanan (yaw +) |
| suar, \|x_suar\| > `deadband` | `speed` | 0 | 0 |
| suar, \|x_suar\| ≤ `deadband` | 0 | `shift`, menjauh dari sisi suar | 0 |
| gate + suar | digabung: yaw dari gate, sway dari suar; suar di tengah menghentikan maju | | |
| tidak ada / deteksi > `max_age` | 0 | 0 | 0 |

Gate dilewati = maju terus selama gate terlihat; setelah gate hilang kapal diam.

## Parameter (`--nama` di `run.py`)

| Parameter | Default | Arti |
|---|---|---|
| `--deadband` | 15 | piksel; suar di dalam ±deadband dianggap menghalangi |
| `--speed` | 0.15 | maju, fraksi stick |
| `--shift` | 0.15 | sway, fraksi stick |
| `--gate-gain` | 0.3 | yaw saat gate di tepi gambar |
| `--sway-dir` | 0 | 0 = menjauh dari suar, 1 = selalu kanan, −1 = selalu kiri |
| `--max-age` | 0.5 | detik; deteksi lebih tua → diam |
| `--seconds` | 60 | batas waktu misi (maks 600) |

## Menjalankan (di Jetson)

```bash
cd ~/AUV/autonomy
P=~/AUV/vision-test/.venv-jetson/bin/python    # venv dengan torch + TensorRT
$P run.py --seconds 20                         # SIMULASI: cetak deteksi dan perintah, Pixhawk tidak disentuh
$P run.py --seconds 20 --send                  # sungguhan: ketik 'jalankan'; Ctrl-C = netral + disarm
```

### Lihat kamera dari laptop (wireless)

```bash
# Jetson:
$P run.py --seconds 120 --view 8090
# Laptop (terminal lain), lalu buka http://localhost:8090 di browser:
ssh -L 8090:127.0.0.1:8090 auv-wifi
```

Kotak abu-abu = semua deteksi, garis hijau = gate yang diikuti, garis putih = tengah gambar.
Viewer hanya mendengar di 127.0.0.1 Jetson; aksesnya lewat SSH, tidak ada port baru ke jaringan.

Tes: `python -m unittest discover -s autonomy/tests`.

## Batas saat ini

- Model hanya punya kelas `gate_frame`; **kelas suar belum ada** (aturan siap, perlu model terlatih suar → tambah di `LABELS`).
- Di ruangan, model memberi kandidat gate palsu (uji 10 Des: 2–3 "gate" tanpa gate). **Jangan `--send` di kolam** sebelum data gate nyata/verifier dipasang.
- `.venv-jetson` belum punya `pymavlink` (perlu untuk `--send`).
- Mode MANUAL tanpa depth hold: kedalaman belum dijaga.
- `deadband` 15 px pada gambar 1920 px sangat sempit; atur setelah uji kolam.
