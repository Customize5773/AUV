# Cara Run KAPAL

## Uji motor (thruster) di darat

Alat: `tools/thruster_bench.py`. Default simulasi; motor hanya berputar dengan `--send --arm` lalu mengetik `jalankan`.
Batas tetap: PWM maks 1550 µs (`--delta` maks 50), maks 2 s per motor, satu motor sekali. Konfigurasi Pixhawk tidak diubah.

### Sebelum mulai

1. Baling-baling dilepas atau kapal diamankan; satu orang memegang kill fisik.
2. Kabel ESC di **MAIN OUT 1–7**. MAIN 1 ada di tengah rail (port ke-7 dari kanan); 6 port paling kanan adalah AUX.
   Konektor: sinyal di baris bawah (S), ground di baris atas (−).
3. Nyalakan Pixhawk dulu, baru baterai ESC. ESC yang menerima sinyal berbunyi sekali lalu diam; beep berulang terus = sinyal tidak sampai (cek posisi/kabel).

### Command (dari laptop, lewat Jetson)

```bash
# 1. Masuk Jetson
ssh auv-wifi
cd ~/AUV && git pull          # pastikan tools/thruster_bench.py versi terbaru

# 2. Simulasi (tidak mengirim apa pun)
.venv-vehicle/bin/python tools/thruster_bench.py $(ls /dev/serial/by-id/*)

# 3. Uji satu motor (contoh motor 1, 1550 µs)
.venv-vehicle/bin/python tools/thruster_bench.py $(ls /dev/serial/by-id/*) --send --arm --channels 1 --delta 50

# 4. Uji semua motor 1–7 berurutan (~20 s per motor)
.venv-vehicle/bin/python tools/thruster_bench.py $(ls /dev/serial/by-id/*) --send --arm --delta 50

# Motor tertentu saja, mis. 2 sampai 4:
.venv-vehicle/bin/python tools/thruster_bench.py $(ls /dev/serial/by-id/*) --send --arm --channels 2 3 4 --delta 50
```

Ketik `jalankan` saat ditanya. **Ctrl-C** kapan saja: uji berhenti dan Pixhawk di-disarm.

### Membaca hasil

| Keluaran | Arti |
|---|---|
| `arm: ACCEPTED` | Pixhawk ter-arm (LED biru menyala tetap) |
| `motor N: ACCEPTED` + `output non-netral: {N: 1550}` | PWM keluar di MAIN OUT N |
| `pixhawk: Motor test timed out!` | Normal: uji selesai, Pixhawk menetralkan output |
| `disarm: ACCEPTED` | Selesai dan aman |
| `pixhawk: Arm motors before testing motors.` | Lupa `--arm` |
| `PERINGATAN: disarm tidak terkonfirmasi` | Putus daya / kill fisik sekarang |

Catatan perilaku ArduSub (terukur 9 Des 2026): Pixhawk disarm sendiri setelah tiap motor dan butuh jeda 10 s, jadi alat arm ulang per motor dengan jeda 11 s.
Catat untuk setiap motor: berputar atau tidak, posisi di kapal, arah dorong (maju/mundur, naik/turun). Data ini dipakai untuk `reverse` di `autonomy/auv_autonomy/thruster_output.py`.
