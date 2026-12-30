# AUV2027 — HydroShips

**Mulai di sini: [peta progres dan posisi kita](STATUS.md).** Ringkasan aktif; laporan bernomor adalah bukti dan riwayat.

**Alur aktif: [VS Code Remote SSH melalui Wi-Fi](CARA-OPERASI-SSH.md).** Migrasi GUI dan bukti pengujian: [laporan 53](plan/53-operasi-ssh-dan-arsip-gui.md).

Panduan perintah kualifikasi, ARENA dan kedua POV: [Cara running simulator](ros2_ws/CARA-RUNNING.md) · hasil uji: [RIWAYAT-SIM](ros2_ws/RIWAYAT-SIM.md).

Perintah kapal asli (Jetson, Pixhawk, WiFi): [Command-Kapal.md](Command-Kapal.md).

Peta kode dan panduan Graphify: [Graphify untuk repo AUV](doc/GRAPHIFY.md).

Repositori persiapan AUV tim HydroShips: operasi Jetson melalui VS Code Remote SSH, simulasi SAUVC dengan ROS 2/Gazebo, rancangan mekanik, serta laporan pengujian.

| Folder | Isi |
| --- | --- |
| `GUI-prototype/` pada Jetson | Arsip GUI lama; dihapus dari laptop sesuai konfirmasi pengguna, layanan dinonaktifkan |
| [tools/](CARA-OPERASI-SSH.md) | Operasi terminal: perangkat, telemetry pasif, uji kamera dan simulator systemd |
| [config/](config/propulsion.json) | Profil tujuh thruster bersama, mandiri dari GUI |
| [ros2_ws/](ros2_ws/README.md) | Workspace SAUVC terpisah: kualifikasi, ARENA, persepsi kamera dan misi autonomous |
| [mechanical/payload-servo/](mechanical/payload-servo/README.md) | Konsep parametrik pelepas payload dan gripper pickup berbasis servo |
| [plan/](plan/README.md) | Keputusan, rencana implementasi dan laporan bukti pengujian |
| [doc/](doc/README.md) | Riset SAUVC, referensi aturan dan arsip sumber |
| [deploy/blueos/](deploy/blueos/README.md) | Eksperimen adaptasi BlueOS resmi untuk Jetson |

## Status simulator (28 Desember 2026)

**Acuan lomba: SAUVC 2027.6.1** (8 Desember; dicek 30 Desember: skor, penalti, kualifikasi dan batas kapal sama dengan 2027.4.1). [Rulebook resmi](https://sauvc.org/rulebook/).

Simulator mengikuti kapal asli: **vision-only (kamera, tanpa pinger)**, bola diambil ulang dengan **elektromagnet berkabel + winch**.

| Bagian | Status |
| --- | --- |
| Kualifikasi | Gate menggantung dari permukaan (lebar 150 cm, dalam ±100 cm); dive → lintas → U-turn → kembali → surface |
| ARENA | Navigation → 3 flare sesuai urutan → bola ke drum biru → ambil ulang dengan magnet → Surfacing Square |
| Aturan | Skor dan penalti 2027.4.1; sentuh flare oranye = abort; abort otomatis setelah 10 s / 5 sentuhan |
| Layout | `scene_variant` 0/1/2 (2 = flare dipindah jauh) |
| Uji unit | 258 tes lulus |
| Regresi | 20 kasus (12 kualifikasi, 8 ARENA); rerun otomatis sekali bila Gazebo crash saat startup |
| Run terbaru | Extended vision + magnet + flare varian 2: **lulus 270,5 poin, penalti 0** |

Detail tiap run, kegagalan dan perbaikannya: [RIWAYAT-SIM.md](ros2_ws/RIWAYAT-SIM.md). Laporan lama (Okt–Nov) tetap di [plan/](plan/README.md).

**Batas:** massa, hambatan, thrust dan kamera belum dikalibrasi ke kapal asli. Ukuran hull, posisi winch dan kamera bawah masih menunggu pengukuran.

## Menjalankan simulasi

Prasyarat dan pemasangan ada di [README workspace](ros2_ws/README.md). Gunakan wrapper workspace untuk memilih lingkungan ROS 2 Humble/Python 3.10 dan Gazebo Fortress yang sesuai.

```bash
cd /home/rasya/AUV/ros2_ws
bash tools/ros.sh build --symlink-install

# Kualifikasi autonomous; default memakai model dinamis dan estimasi sensor
bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 autonomous:=true

# ARENA: Navigation, flare dan blue drum
bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=finals autonomous:=true

# ARENA extended: drum biru + ambil ulang dengan magnet (vision-only)
bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=finals autonomous:=true extended:=true
```

Jalankan satu mode setiap kali; hentikan mode sebelumnya sebelum membuka mode lain pada domain/partition yang sama. Tambahkan `headless:=true` untuk pengujian tanpa jendela. Simulasi terisolasi di `/home/rasya/AUV/ros2_ws` dan tidak menjalankan MAVLink atau output hardware.

## Laporan dan bukti

| Laporan | Isi |
| --- | --- |
| [15 — Kualifikasi autonomous](plan/15-hasil-kualifikasi-autonomous.md) | Alur misi, optimasi waktu dan jarak U-turn |
| [17 — Persepsi dan ARENA](plan/17-hasil-arena-autonomous.md) | Ketahanan deteksi, perbaikan gate dan misi blue drum |
| [18 — Dinamika dan estimasi sensor](plan/18-dinamika-dan-estimasi-sensor.md) | Model gaya, instrumen virtual dan pengujian gangguan |
| [19 — Penilaian dan rancangan servo](plan/19-penilaian-arena-dan-rancangan-servo.md) | Perhitungan skor, perbedaan interpretasi contoh aturan dan konsep dropper |
| [43 — Isolasi bridge kamera](plan/43-isolasi-bridge-kamera-dan-sensor.md) | 160 tes; enam eksperimen A/B/fault + empat penerimaan default, termasuk hold 180 s; guard tetap aktif |
| [42 — Diagnosis lokasi stale_sensors](plan/42-diagnosis-lokasi-stale-sensors.md) | 157 tes; 11 run matriks utama, empat lokasi fault terbedakan; sebab historis tetap tak teridentifikasi |
| [41 — Audit dan migrasi 2027.3.2](plan/41-audit-dan-migrasi-rulebook-2027-3-2.md) | 148 tes; tiga kualifikasi dan dua ARENA lulus, sumber dikunci dan delta diaudit |
| [40 — Rencana solusi berikutnya](plan/40-rencana-solusi-dan-validasi-berikutnya.md) | Tahap audit selesai; diagnosis, konsistensi dan optimasi lanjutan masih terbuka |
| [39 — Benchmark dan percepatan U-turn](plan/39-benchmark-dan-percepatan-uturn.md) | 147 tes; tiga pasangan lulus dan lebih cepat; fixture tetap 2027.2.1 |
| [38 — Fault runtime setelah gerak](plan/38-fault-runtime-setelah-gerak.md) | 146 tes; delapan respons fault dan satu misi normal lulus |
| [37 — Fault setelah start](plan/37-fault-setelah-start.md) | Empat fault native terikat start; lima respons fault dan satu kualifikasi normal lulus |
| [36 — Investigasi stale_sensors](plan/36-investigasi-stale-sensors.md) | Diagnostik, dua hold lulus, satu fault bridge saat misi aktif; gangguan historis masih terbuka |
| [35 — Kualitas kalibrasi DVL sebelum start](plan/35-kualitas-kalibrasi-dvl-sebelum-start.md) | Kesiapan berdasarkan ketidakpastian bias; 139 tes, 5/6 percobaan diterima |
| [34 — Hold panjang dan variasi arus](plan/34-uji-hold-panjang-dan-variasi-arus.md) | 134 tes unit; 3/4 run diterima, satu hold 180 detik gagal drift |
| [33 — Sinkronisasi kamera dan estimator](plan/33-sinkronisasi-kamera-dan-estimator.md) | 132 tes unit dan tujuh kualifikasi lulus; koreksi konsisten pada lima kasus prior |
| [32 — Surface hold dan koreksi prior](plan/32-surface-hold-dan-koreksi-prior.md) | Hold aktif opt-in, disarm saat fault, koreksi visual gate survei dan startup sensor parsial |
| [31 — Kalibrasi DVL dalam arus](plan/31-kalibrasi-dvl-dalam-arus.md) | Penahan preflight, konfirmasi kalibrasi dan akurasi lima run |
| [30 — Pengujian keandalan berulang](plan/30-pengujian-keandalan-berulang.md) | 18 run + satu pengulangan, 14 diterima; perbaikan integrasi DVL, batas prior dan kegagalan dalam arus |
| [29 — Validasi flare dan penerimaan ulang](plan/29-validasi-flare-dan-penerimaan-ulang.md) | Landmark, akustik hampir vertikal, retensi saat miring dan penerimaan lima fixture |
| [27 — Kalibrasi DVL dan GUI](plan/27-kalibrasi-dvl-dan-penerimaan-gui.md) | Koreksi bias preflight, penerimaan Gazebo + dua POV, dan batas akurasi |
| [26 — ARENA dinamis dan estimator](plan/26-arena-dinamika-dan-estimasi-sensor.md) | Model gaya bersama kualifikasi, isolasi ground truth dan penerimaan ulang |
| [24 — Migrasi dan uji 2027](plan/24-migrasi-dan-uji-arena-2027.md) | Profil default 2027, hasil runtime dan batas pembuktian |
| [20 — Pinger, pickup dan servo simulator](plan/20-pinger-pickup-dan-servo-simulator.md) | Mekanisme tambahan, dua fixture penerimaan dan batas model |

Log, trajectory, hasil referee dan ringkasan JSON berada secara lokal di `ros2_ws/evidence/`, yang diabaikan Git. Laporan menautkan artefak tersebut; artefak tidak otomatis tersedia pada clone baru. Percobaan gagal dipertahankan terpisah dari run penerimaan.

## Pekerjaan fisik yang tersisa

- Ukur kapal asli (hull, titik terendah/tertinggi, keluaran winch, panjang kabel, kamera bawah) lalu masukkan ke simulator.
- Kalibrasi thrust/PWM, massa, buoyancy, drag dan kamera DWE di kolam.
- Uji elektromagnet + winch basah (hover di atas drum).
- Uji ALT_HOLD dari Jetson vs QGC di kolam (backup parameter Pixhawk dulu).
- Antena WiFi di atas permukaan air agar SSH tetap tersambung saat kapal mengapung.

## Operasi onboard

Gunakan [panduan SSH](CARA-OPERASI-SSH.md) dan [Command-Kapal.md](Command-Kapal.md). Laptop membuka `/home/aero/AUV` pada Jetson melalui `auv-wifi`. Perintah simulasi terisolasi dari hardware dan tidak mengirim MAVLink.
