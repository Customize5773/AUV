# Posisi kita — simulasi ROS SAUVC

Diperbarui **28 Desember 2026**. Ringkasan aktif. Rincian tiap run ada di [RIWAYAT-SIM.md](ros2_ws/RIWAYAT-SIM.md), laporan lama (Okt–Nov) di [plan/](plan/README.md), dan versi lama halaman ini di riwayat git.

**Tujuan:** menguji misi autonomous sesuai rulebook sebelum dipindah ke AUV nyata. Bukti saat ini masih dari simulator.

**Acuan lomba: SAUVC 2027.6.1** (diubah panitia 8 Desember; dicek 30 Desember: aturan teknis sama dengan 2027.4.1). [Rulebook resmi](https://sauvc.org/rulebook/).

## Kapal asli yang ditiru simulator

- Hanya kamera (vision-only), **tanpa pinger/hydrophone**.
- Ambil ulang bola (Target Reacquisition) dengan **elektromagnet berkabel + winch**, bukan gripper.
- Kontrol Pixhawk ALT_HOLD dari Jetson; kill switch GPIO (pin 31 HIGH = ARM).

## Status

| Bagian | Status |
| --- | --- |
| Kualifikasi | Gate menggantung dari permukaan (lebar 150 cm, dalam ±100 cm). Regresi 12/12 lulus |
| ARENA | Navigation → 3 flare berurutan → drum biru → magnet ambil ulang → Surfacing Square |
| Aturan | Skor/penalti 2027.4.1; sentuh flare oranye = abort; abort otomatis setelah 10 s / 5 sentuhan |
| Layout | `scene_variant` 0/1/2 (2 = flare dipindah jauh) |
| Magnet | Coba ulang sampai 3× bila luput; diuji dengan `SAUVC_MAGNET_MISSES=1` (lulus 289,4) |
| Uji unit | 258 tes lulus |
| Regresi penuh | 20 kasus (12 kualifikasi + 8 ARENA), 19/20 + 1 lulus setelah rerun (crash Gazebo saat startup, bug upstream) |
| Rerun otomatis | Kasus diulang sekali bila Gazebo crash sebelum misi mulai; bukti crash disimpan di `ign-crash/` |
| Run terbaru | Extended vision + magnet + flare varian 2: **lulus 270,5 poin, penalti 0** |

## Hasil kunci (Desember)

| Run | Hasil |
| --- | --- |
| `vision-ext-flare2` | Lulus 270,5 — drum biru 30, reacquisition 60, flare 60 + bonus urutan 60, penalti 0 |
| `vision-ext-91` | Lulus 269,2 — extended vision-only |
| `magnet-miss1-0137` | Lulus 289,4 — magnet sengaja luput sekali, coba ulang berhasil |
| `reliability-1227-all20` | 19/20; `q-current-42` gagal karena ign segfault startup, rerun lulus |
| `reliability-1223-gatehang` | 12/12 kualifikasi setelah gate dikembalikan menggantung |
| `reliability-1222-hardexit` | 18/18, crash shutdown command_guard hilang |

## Belum dibuktikan / menunggu

- **Ukuran kapal asli:** panjang/lebar hull, titik terendah/tertinggi, keluaran dan panjang maks kabel winch, posisi kamera bawah. Setelah ada → masuk `vehicle_geometry.py` dan konstanta winch, lalu regresi ulang.
- Kalibrasi massa, drag, thrust/PWM dan kamera DWE di kolam.
- Uji magnet + winch basah; uji ALT_HOLD Jetson vs QGC (backup parameter Pixhawk dulu).
- Antena WiFi di atas permukaan agar SSH tetap tersambung di kolam ([Command-Kapal.md](Command-Kapal.md)).

## Cara menjalankan

Perintah lengkap: [CARA-RUNNING.md](ros2_ws/CARA-RUNNING.md).
