# Cara Running Simulator SAUVC 2027 — daftar command

Semua dari laptop, folder `~/AUV/ros2_ws`. Menutup jendela Gazebo / Ctrl+C = simulator berhenti. `DONE`/`ABORT` = selesai; ulangi dengan launch lagi.

```bash
cd ~/AUV/ros2_ws
export ROS_DOMAIN_ID=86 IGN_PARTITION=sauvc_practice   # di setiap terminal (jangan dua simulator di domain sama)
```

## 1. Build

```bash
bash tools/ros.sh build --symlink-install    # sekali, atau setelah kode simulator/plugin berubah
```

## 2. Misi (Terminal 1)

```bash
# Kualifikasi otomatis TANPA DVL (seperti kapal asli: kamera + IMU + tekanan), mulai ~3 s (lane 1/2/3)
# kedalaman = akselerometer + koreksi tekanan (error ~0,6 cm); x,y tidak diestimasi
bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=qualification autonomous:=true vehicle_model:=dynamic lane:=1

# Kualifikasi di air kolam SAUVC (biru jernih, diukur dari frame bawah air HyFeb)
bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=qualification autonomous:=true vehicle_model:=dynamic lane:=1 conditions_file:="$PWD/src/sauvc_sim/config/water-sauvc.json"

# ARENA TANPA DVL (default): posisi x,y = dead-reckoning dari gaya thruster + heading IMU, dikoreksi landmark (gate/flare/drum) + estimasi arus, mulai ~3 s. Tambah dvl:=true untuk versi lama
# ARENA blue drum: flare → gate → bola flare (urutan B-R-Y) → drop ke drum → Surfacing Square
bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=finals autonomous:=true vehicle_model:=dynamic flare_order:=B-R-Y

# ARENA, drop ke drum merah berpinger
bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=finals autonomous:=true vehicle_model:=dynamic prefer_pinger:=true

# ARENA manual (tanpa autonomy), skenario extended
bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=finals autonomous:=false extended:=true vehicle_model:=dynamic scene_variant:=1 blue_drum:=3 pinger_drum:=4 flare_order:=Y-B-R

# Tambahan opsional di akhir launch:
#   surface_hold:=true                                              tahan posisi setelah surface
#   conditions_file:="$PWD/src/sauvc_sim/config/water-light.json"   kamera dengan efek air keruh
#   conditions_file:="$PWD/src/sauvc_sim/config/water-sauvc.json"       air kolam SAUVC (biru jernih, dari 300 frame bawah air HyFeb)
```

## 3. Kamera (Terminal 2 dan 3)

```bash
bash tools/ros.sh python tools/pov_viewer.py front    # POV kamera depan + label deteksi
bash tools/ros.sh python tools/pov_viewer.py bottom   # POV kamera bawah + label deteksi
```

## 4. Trial video kapal (hitungan waktu)

```bash
# Terminal 1: arena + kapal dinamis, tanpa autonomy
bash tools/ros.sh launch sauvc_sim arena.launch.py vehicle_model:=dynamic perception:=false

# Terminal 2, pilih satu:
M=naik:-500:3,maju:500:13,putar:300:12,maju:500:4,naik:500:4
bash tools/ros.sh python tools/video_run_sim.py --steps $M                    # jalankan urutan langsung
bash tools/ros.sh python tools/video_run_sim.py --steps $M --switch-after 5   # simulasi switch start ditekan di detik 5
ssh -t auv-wifi "cd ~/AUV/autonomy && ~/AUV/.venv-vehicle/bin/python video_run.py --steps $M --down 0 --send" \
  | bash tools/ros.sh python tools/video_run_sim.py --follow                  # KAPAL ASLI + Gazebo ikut bersamaan
```

## 5. Uji otomatis (hasil ke JSON)

**Laptop ini tanpa swap dan pernah crash saat Gazebo jalan (19 Des).** Bungkus tiap uji dengan `tools/sim_safe.sh`:
semua proses simulasi dibatasi 7 GB RAM (`SIM_MEM`), prioritas `nice` (`SIM_NICE`, default 10), dan dihentikan bila RAM tersedia laptop < 2 GB
(`SIM_MINFREE_MB`). Hanya satu simulator sekaligus. Puncak RAM dicetak di akhir.
```bash
bash tools/sim_safe.sh bash tools/ros.sh python tools/check_arena.py ...      # sama untuk check_reliability.py

SIM_NICE=0 bash tools/sim_safe.sh ...    # prioritas CPU normal (uji stale_sensors)
```

Run lengkap magnet tanpa DVL (a-pinger-91, ±8–10 menit):
```bash
o=evidence/<nama-run> && mkdir -p $o && ROS_DOMAIN_ID=87 IGN_PARTITION=sauvc_qcur \
  bash tools/sim_safe.sh bash tools/ros.sh python tools/check_arena.py --vehicle-model dynamic \
  --conditions evidence/magnet-1217b-a-pinger-91/a-pinger-91-conditions.json --output $o/a-pinger-91.json \
  --extended --scene-variant 1 --blue-drum 3 --pinger-drum 4 --order Y-B-R > $o/console.log 2>&1
# tambah --dvl untuk run dengan DVL
```

```bash
run=$(mktemp -d evidence/qual-XXXXXX)
bash tools/ros.sh python tools/check_qualification.py --edition 2027 --vehicle-model dynamic --gui --pov --lane 1 --output $run/check.json   # kualifikasi + GUI
bash tools/ros.sh python tools/check_arena.py --edition 2027 --vehicle-model dynamic --gui --pov --output $run/arena.json                     # ARENA + GUI
bash tools/ros.sh python tools/check_arena.py --dvl --edition 2027 --compact --extended --vehicle-model dynamic --pinger-drum 4 --output $run/drum4.json   # badan kompak, drum pinger 4 (masih butuh DVL, presisi mm)
bash tools/ros.sh python tools/check_reliability.py --suite qualification --output evidence/reliability-$(date +%m%d-%H%M)   # uji berulang tanpa jendela
```


Lulus = JSON berisi `passed: true`. Uji berulang kualifikasi tanpa DVL (17 Des): **12/12 lulus** termasuk arus 2 cm/s; setelah putar balik kapal mundur ≤1,2 m bila gate belum terlihat (dulu berbalik terlalu dekat gate → `gate_not_found`); `stationary` = diam relatif terhadap air (motor mati boleh ikut arus, rulebook tidak mewajibkan diam), batas tetap 1 cm/20 sampel. ARENA tanpa DVL (13 Des): lulus penuh (3 flare, drum biru, Surfacing Square), error posisi maks 0,62 m; dengan koreksi landmark (gate/flare/drum) + estimasi arus: uji berulang 15 Des 5/5 lulus (nominal ×2, susunan 1 `a-prior`, redup, arus 2 cm/s); square punya penanda di dua sisi, kapal memilih sisi dekat; checker kini menunggu vonis referee sebelum menilai (dulu bisa membaca hasil terlalu cepat); `a-pinger-91` (extended, DVL) kini mengambil bola dengan elektromagnet berkabel (lihat bagian Magnet); controller JSON mencatat offset/arus/pose per state; massa/hambatan di `config/dynamics.yaml` perlu dikalibrasi di kolam untuk kapal asli, arus tidak terukur. Hapus `--gui --pov` untuk jalan tanpa jendela.

## 6. Pantau / rekam

```bash
bash tools/ros.sh topic echo /sauvc/state/health            # status estimator + kalibrasi DVL
bash tools/ros.sh topic echo /sauvc/surface_hold/status     # status surface hold
bash tools/ros.sh bag record -o evidence/bag-$(date +%H%M%S) /sauvc/camera_bottom/image_raw /sauvc/perception/bottom /sauvc/arena/state /sauvc/state/health   # rekam kamera + state
```

## 7. Masalah umum

| Gejala | Command / tindakan |
|---|---|
| `PyQt5` tidak ditemukan | `python3 -m pip --python .venv-ros310/bin/python install --ignore-installed PyQt5==5.15.11` |
| POV kosong | `bash tools/ros.sh topic info /sauvc/perception/front/image_annotated` (harus ada publisher) |
| `ABORT stale_front/stale_bottom` | hentikan, pastikan hanya satu simulator jalan, launch ulang |
| `fixed_gripper_unreachable` | jalur gripper kaku (DESCEND) ditolak; badan standar memakai magnet, atau pakai `--compact` |
| `magnet_unreachable` / `magnet_no_capture` / `magnet_lost` | kabel winch terlalu pendek / bola tak tertangkap 25 s / bola lepas saat naik |

Detail riwayat/hasil uji ada di `plan/` (laporan 31, 32, 35, 42, 43, 79, 80).

Catatan air (17 Des): warna air + rasio redam kanal RGB diukur dari frame asli, kekuatan redam (`water_attenuation`) dan kecerahan
dicocokkan agar rata-rata warna dan kontras gambar simulasi = frame asli kolam SAUVC (warna cocok, kontras 20 vs 38 karena adegan
simulasi polos — garis lintasan/pantulan cahaya dasar belum ada).
Kolam seperti foto rulebook (17 Des): garis lintasan biru tua (10 lintasan @2,5 m, ujung T 2 m dari dinding), keramik + dinding biru muda,
air SAUVC jernih (`water-sauvc.json`, redam 0,06/m: gate 10 m terlihat). Uji berulang 17/18 lulus (`evidence/reliability-1217-pool`);
garis lintasan tidak mengganggu deteksi drum biru; `a-pinger-91` dulu gagal `fixed_gripper_unreachable` (lama).
Pantulan cahaya dasar (kaustik statis, berulang mulus tiap 2 m) + riak permukaan 3× lebih kuat (`tools/prepare_pool_assets.py`):
kontras kamera 27 → 31 (foto rulebook 47); 3 kasus perwakilan lulus (q-nominal-91, q-current-91, a-nominal-7).
Tali pembatas lintasan (9 tali, pelampung kuning/hijau di permukaan) + pantulan permukaan (sisi bawah air terlihat, sedikit bercahaya):
pelampung kuning berbayang tampak oranye → detektor gate sim kini membuang baris oranye mendatar (>25% lebar) dan
mensyaratkan tiang tegak (tinggi ≥ 2× lebar); tanpa ini `q-current-91` gagal `outside_gate_opening` (2/2). Setelah perbaikan
3 kasus perwakilan lulus (q-nominal-91, q-current-91, a-nominal-7).
Uji berulang penuh dengan tali + permukaan (17 Des, `evidence/reliability-1217-ropes`): 17/18 lulus (12/12 kualifikasi, 5/6 ARENA);
`a-pinger-91` dulu gagal `fixed_gripper_unreachable` (lama).

### Magnet berkabel (Target Reacquisition, 17 Des)
Sama dengan kapal asli: elektromagnet tergantung kabel winch di bawah lambung (maks 0,6 m, 8 cm/s).
Topik: `/sauvc/magnet/on` (Bool) dan `/sauvc/magnet/length` (Float64, meter); telemetri `magnet_attached`, `winch_length`.
Alur misi: MAGNET_ALIGN (melayang di atas drum, z −1,54) → MAGNET_LOWER (turunkan kabel, magnet nyala) → MAGNET_RAISE (gulung) → TO_SQUARE.
Run `evidence/magnet-1217b-a-pinger-91`: bola tertangkap ±3 s, misi DONE, skor 290,7 (target_reacquisition 60).
Masih gagal satu cek: `accuracy_reference` — drift posisi DVL 0,37 m > batas 0,2 m (naik setelah detik ~200 saat kapal melaju 0,5 m/s);
ini masalah estimator DVL misi panjang, bukan magnet. `a-pinger-91` satu-satunya kasus yang xy-nya dinilai.
Tanpa DVL (kapal asli, `evidence/magnet-1217-nodvl-a-pinger-91`): ABORT `magnet_no_capture` — magnet turun 0,86 m di samping bola
(radius tangkap 4 cm).
Perbaikan 18 Des (tanpa DVL):
- Penyelarasan visual: MAGNET_ALIGN mencari bola dari z −1,09 (kamera bawah ~0,75 m di atas bola, bola ±24 px; detektor min 18 px —
  dari z −0,6 bola terlalu kecil) dengan spiral ≤1,2 m di sekitar perkiraan drum; turun ke hover hanya bila fix kamera bawah <10 cm.
  Fix ≤10 s tetap dipakai karena bayangan kapal menutup bola saat tepat di atasnya.
- Estimator: arus terestimasi kini hanya diintegrasikan ≤10 s setelah koreksi landmark terakhir (`DRIFT_HOLD`); sebelumnya arus palsu
  0,02 m/s menggeser kerangka 3 m selama hover. `a-current` (arus 2 cm/s) tetap lulus (`evidence/drifthold-1218-a-current`).
- Run `magnet-1218e`: 29 fix bola, kapal berhenti tepat di atas bola (selisih 2 cm) tapi tak turun karena fix basi → diperbaiki di atas.
Lanjutan 19 Des (tanpa DVL, semua lewat `tools/sim_safe.sh`, puncak RAM sim ±1,6–1,9 GB):
- `1219b`: kapal 3 cm di atas bola, turun, lalu naik lagi karena fix > 10 s → **kunci**: sekali turun karena fix valid, tetap di hover
  (lepas kunci hanya bila fix baru > 0,3 m).
- `1219c`: magnet menyala, kabel turun, terdekat 5,4 cm (radius tangkap 4 cm): **bola menggelinding 3,5 mm/s di dasar drum** →
  **coba ulang**: tak tertangkap 12 s → gulung, ukur ulang dari tinggi, turun lagi; maks 3 kali lalu `magnet_no_capture`.
- `1219d`: 134 fix, kapal mandek 4 cm dari bola (toleransi 3 cm) → gain dekat target 0,8 → 2,0 (< 0,2 m). Belum teruji:
- `1219e`: gagal lebih awal `payload_not_inside_selected_drum` (bola lepas di luar drum; variasi posisi tanpa DVL).
- 3 run berulang (`magnet-1219-rep1..3`): rep2 **bola tertangkap magnet (2 cm) dan terangkat** → TO_SQUARE → ABORT `stale_sensors`
  (skor 256, retensi ✔; penyelarasan 97 s); rep1 timeout di MAGNET_ALIGN (375 fix, tak pernah < 3 cm); rep3 `stale_sensors` di detik 22.
  Berikutnya: (1) `stale_sensors` — cek apakah `nice 10` di sim_safe penyebabnya (uji `nice -n 0`); (2) penyelarasan lambat — catat
  selisih kontroler di history untuk melihat kenapa tak mencapai 3 cm.
