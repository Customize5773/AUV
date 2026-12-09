# Cara Run KAPAL

## Uji motor (thruster) di darat

Alat: `tools/thruster_bench.py`. Default simulasi; motor hanya berputar dengan `--send --arm` lalu mengetik `jalankan`.
Satu motor sekali. Konfigurasi Pixhawk tidak diubah. Kecepatan dan lama nyala bisa diatur (lihat bawah).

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

### Mengatur kecepatan dan lama nyala

| Opsi | Arti | Rentang | Default |
|---|---|---|---|
| `--delta` | Kecepatan: µs dari netral 1500. Positif = maju, negatif = arah balik | −400 … 400 (= 1100 … 1900 µs) | 30 |
| `--seconds` | Lama nyala per motor | > 0 … 10 s | 1,5 |

`--delta` lebih dari ±50 meminta konfirmasi tambahan (ketik `ya`): kapal harus diikat/aman. Di luar rentang ditolak.
ESC biasanya diam di sekitar 1500 µs (zona mati), jadi mulai dari ±50.

```bash
# Motor 1 pelan 3 detik
.venv-vehicle/bin/python tools/thruster_bench.py $(ls /dev/serial/by-id/*) --send --arm --channels 1 --delta 50 --seconds 3
# Motor 1 lebih cepat (1600 µs) 2 detik
.venv-vehicle/bin/python tools/thruster_bench.py $(ls /dev/serial/by-id/*) --send --arm --channels 1 --delta 100 --seconds 2
# Motor 6 arah balik (1400 µs) 2 detik
.venv-vehicle/bin/python tools/thruster_bench.py $(ls /dev/serial/by-id/*) --send --arm --channels 6 --delta -100 --seconds 2
```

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

### Hasil arah motor (9 Des 2026, `--delta 50`)

| Motor / MAIN OUT | Arah dorong | Catatan |
|---|---|---|
| 1 | maju | |
| 2 | maju | |
| 3 | **mundur** | berlawanan dengan 1, 2, 4 pada perintah yang sama |
| 4 | maju | |
| 5 | ke atas | |
| 6 | **ke bawah** | berlawanan dengan 5 dan 7 pada perintah yang sama |
| 7 | ke atas | |

Catat untuk setiap motor: berputar atau tidak, posisi di kapal, arah dorong (maju/mundur, naik/turun). Data ini dipakai untuk `reverse` di `autonomy/auv_autonomy/thruster_output.py`.

## Uji perintah gerak lewat Pixhawk (kapal DIIKAT)

Alat: `tools/motion_bench.py`. Mengirim perintah seperti joystick (`MANUAL_CONTROL`), jadi Pixhawk sendiri yang
membagi ke 7 motor, termasuk koreksi arah motor 3 dan 6. Pixhawk harus sudah di mode MANUAL; alat tidak mengubah mode
atau parameter. Default simulasi; kirim dengan `--send` lalu ketik `jalankan`. Selalu disarm di akhir (juga Ctrl-C).

| Opsi | Arti | Rentang | Default |
|---|---|---|---|
| `--axis` | `maju`, `samping`, `naik`, `putar` | | wajib |
| `--level` | Kekuatan stick dari 1000; negatif = mundur/kiri/turun | −300 … 300 | 150 |
| `--seconds` | Lama | > 0 … 5 s | 2 |

```bash
.venv-vehicle/bin/python tools/motion_bench.py $(ls /dev/serial/by-id/*) --axis maju                # simulasi
.venv-vehicle/bin/python tools/motion_bench.py $(ls /dev/serial/by-id/*) --axis maju --send
.venv-vehicle/bin/python tools/motion_bench.py $(ls /dev/serial/by-id/*) --axis naik --send
.venv-vehicle/bin/python tools/motion_bench.py $(ls /dev/serial/by-id/*) --axis putar --send
```

Lulus bila: `maju` → motor 1–4 semua mendorong maju; `naik` → motor 5–7 semua mendorong ke atas;
`putar` → kapal cenderung berputar searah jarum jam (dilihat dari atas). Alat juga mencetak PWM output 1–7 dan
selisihnya dari 1500, untuk dibandingkan dengan pengamatan.


## Lihat kamera dari laptop (viewer)

### Di Jetson:
```bash
cd ~/AUV/autonomy
~/AUV/vision-test/.venv-jetson/bin/python run.py --seconds 120 --view 8090
```
Di laptop, buka terminal baru:
```bash
ssh -L 8090:127.0.0.1:8090 auv-wifi
```
Buka browser laptop di http://localhost:8090.


maju, naik, putar
```bash
cd ~/AUV

# MAJU (level 500 ≈ 1600 µs, 10 detik)
.venv-vehicle/bin/python tools/motion_bench.py $(ls /dev/serial/by-id/*) --axis maju --level 500 --seconds 10 --send

# NAIK
.venv-vehicle/bin/python tools/motion_bench.py $(ls /dev/serial/by-id/*) --axis naik --level 500 --seconds 10 --send

# PUTAR (kanan / searah jarum jam)
.venv-vehicle/bin/python tools/motion_bench.py $(ls /dev/serial/by-id/*) --axis putar --level 500 --seconds 10 --send
```
### Hasil uji gerak lewat Pixhawk (10 Des 2026, kapal diikat, level 500 ≈ 1600 µs)

Firmware `CUSTOM_7T` (ArduSub 4.1.0) **menukar sumbu sway dan yaw** pada `MANUAL_CONTROL`. Tidak bisa
diperbaiki lewat parameter/skrip (mixer dikompilasi di firmware, `/APM/scripts` kosong). Dikoreksi di kode:
`autonomy/auv_autonomy/pixhawk_link.py` (`Y_FROM, R_FROM`); Pixhawk tidak diubah.

| `--axis` | Dikirim | Hasil | Motor 1–4 |
|---|---|---|---|
| maju | x | maju ✅ | semua maju (Pixhawk membalik motor 3) |
| naik | z | naik ✅ | motor 5–7 ke atas (Pixhawk membalik motor 6) |
| putar | y | searah jarum jam ✅ | dari pengamatan gerak kapal (pola per motor belum dicatat) |
| samping | r | sway kanan ✅ | 1 mundur, 2 maju, 3 maju, 4 mundur (dicek per motor) |

Bila firmware kelak dibetulkan, ubah `Y_FROM, R_FROM` kembali ke `('lateral', 1), ('yaw', 1)` lalu uji ulang.


cd ~/AUV/autonomy
~/AUV/vision-test/.venv-jetson/bin/python run.py --seconds 30 --view 8090 --send