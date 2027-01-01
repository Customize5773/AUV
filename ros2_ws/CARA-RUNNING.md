# Cara Running Simulator SAUVC 2027

Riwayat hasil uji: [RIWAYAT-SIM.md](RIWAYAT-SIM.md). **Hanya satu simulator sekaligus** (GUI atau uji otomatis, jangan dua).
Kapal sim = ukuran kapal asli 48 × 40,5 × 20 cm, vision saja (kapal asli tanpa hydrophone), ambil ulang bola pakai magnet + winch.

## 0. Setiap terminal

```bash
cd ~/AUV/ros2_ws
export ROS_DOMAIN_ID=86 IGN_PARTITION=sauvc_practice
```

## 1. Build (sekali / setelah `git pull` atau kode berubah)

```bash
bash tools/ros.sh build --symlink-install
```

## 2. Lihat misi di GUI

| Misi | Command |
|---|---|
| Kualifikasi lane 1 (1/2/3) | `bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=qualification autonomous:=true vehicle_model:=dynamic lane:=1` |
| Kualifikasi, air kolam SAUVC | tambahkan `conditions_file:="$PWD/src/sauvc_sim/config/water-sauvc.json"` |
| **Final seperti kapal asli** (vision, drum biru + magnet) | `bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=finals autonomous:=true extended:=true vehicle_model:=dynamic scene_variant:=1 blue_drum:=3 pinger_drum:=4 flare_order:=Y-B-R` |
| Final standar (drum biru, tanpa ambil ulang) | `bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=finals autonomous:=true vehicle_model:=dynamic flare_order:=B-R-Y` |
| Final drum pinger (sim saja) | `bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=finals autonomous:=true vehicle_model:=dynamic prefer_pinger:=true` |
| Final dikendalikan manual | command "Final seperti kapal asli" dengan `autonomous:=false` |

Opsi tambahan di akhir launch:
- `scene_variant:=2` = flare diacak jauh (rulebook: di mana saja)
- `surface_hold:=true`
- `conditions_file:="$PWD/src/sauvc_sim/config/water-light.json"`

`launch` tidak berhenti sendiri setelah DONE: tekan Ctrl-C.

Kamera kapal (terminal baru):
```bash
bash tools/ros.sh python tools/pov_viewer.py front
```
```bash
bash tools/ros.sh python tools/pov_viewer.py bottom
```

## 3. Uji dengan GUI + hasil lulus/gagal (JSON)

```bash
# Kualifikasi
run=$(mktemp -d evidence/qual-XXXXXX) && bash tools/ros.sh python tools/check_qualification.py --edition 2027 --vehicle-model dynamic --gui --pov --lane 1 --output $run/check.json
```
```bash
# Final seperti kapal asli (±8 menit)
run=$(mktemp -d evidence/arena-XXXXXX) && bash tools/ros.sh python tools/check_arena.py --edition 2027 --vehicle-model dynamic --gui --pov --extended --scene-variant 1 --blue-drum 3 --pinger-drum 4 --order Y-B-R --output $run/arena.json
```

## 4. Uji otomatis tanpa jendela (aman RAM)

```bash
# Regresi: --suite qualification (12 kasus, ±35 menit) | arena (8 kasus, ±50 menit) | all
bash tools/sim_safe.sh bash tools/ros.sh python tools/check_reliability.py --suite qualification --output evidence/reliability-$(date +%m%d-%H%M)
```
```bash
# Satu kasus dari regresi (nama: q-nominal-7, a-vision-91, ...)
bash tools/sim_safe.sh bash tools/ros.sh python tools/check_reliability.py --case a-vision-91 --output evidence/case-$(date +%m%d-%H%M)
```
```bash
# Retry magnet: nyala pertama sengaja luput (SAUVC_MAGNET_MISSES=N)
o=evidence/magnet-miss-$(date +%m%d-%H%M) && mkdir -p $o && SAUVC_MAGNET_MISSES=1 bash tools/sim_safe.sh bash tools/ros.sh python tools/check_arena.py --vehicle-model dynamic --conditions evidence/magnet-1217b-a-pinger-91/a-pinger-91-conditions.json --output $o/arena.json --extended --scene-variant 1 --blue-drum 3 --pinger-drum 4 --order Y-B-R > $o/console.log 2>&1
```

Lulus = `passed: true` di JSON. Prioritas CPU normal: awali dengan `SIM_NICE=0`. Batas RAM: `SIM_MEM=7G`.

## 5. Trial video kapal (gerak langkah, tanpa vision)

```bash
# Terminal 1
bash tools/ros.sh launch sauvc_sim arena.launch.py vehicle_model:=dynamic perception:=false
```
```bash
# Terminal 2
M=naik:-300:3,maju:500:13,putar:180:20,maju:500:4,naik:300:4
bash tools/ros.sh python tools/video_run_sim.py --steps $M
```

## 6. Pantau

```bash
bash tools/ros.sh topic echo /sauvc/state/health
```
```bash
bash tools/ros.sh topic echo /sauvc/surface_hold/status
```
```bash
bash tools/ros.sh bag record -o evidence/bag-$(date +%H%M%S) /sauvc/camera_bottom/image_raw /sauvc/perception/bottom /sauvc/arena/state /sauvc/state/health
```

## 7. Masalah umum

| Gejala | Tindakan |
|---|---|
| `PyQt5` tidak ada | `python3 -m pip --python .venv-ros310/bin/python install --ignore-installed PyQt5==5.15.11` |
| `ros2` error `rclpy._rclpy_pybind11` | jangan pakai `ros2` langsung di laptop; pakai `bash tools/ros.sh ...` |
| POV kosong | `bash tools/ros.sh topic info /sauvc/perception/front/image_annotated` |
| `stale_front/bottom/sensors` | pastikan satu simulator; coba `SIM_NICE=0` |
| `magnet_no_capture` | bola tak tertangkap (3× coba) |
| `ign-1 process has died` saat startup (regresi) | bug Gazebo; regresi otomatis ulang sekali, bukti di `<output>/ign-crash/` |
| segfault (−11) saat shutdown, misi DONE | crash teardown DDS intermiten; ulang kasusnya |
| `payload_not_inside_selected_drum` (pinger) | kalibrasi `PINGER_Z` di `src/sauvc_sim/sauvc_sim/acoustics.py` |
| Penalti sentuh drum saat ambil ulang | naikkan `MAGNET_HOVER` di `vehicle_geometry.py` |

## 8. Knob ukuran kapal asli (`src/sauvc_sim/sauvc_sim/vehicle_geometry.py`)

Cukup diisi di file ini; nilai winch diteruskan ke plugin lewat SDF. Lalu build ulang (§1) dan regresi (§4).

| Knob | Isi |
|---|---|
| `HULL_MIN` / `HULL_MAX` | batas hull (m, dari mesh); **31 Des: ukuran asli 48 × 40,5 × 20 cm** (mesh diskala) |
| `MAGNET_WINCH_Z` | tinggi keluar kabel winch: **belum diukur** |
| `MAGNET_MAX` | panjang kabel maks: **belum diukur**, sim 0,6 m |
| `MAGNET_HOVER` | celah dasar hull di atas bibir drum |
| `ANCHOR_RANGE` (arena_mission.py) | landmark lebih jauh dari ini (15 m) tidak mengoreksi posisi; jarak monokular kasar |
| `BOTTOM_CAMERA_POSITION` | posisi kamera bawah (hadap bawah): **tempat di kapal asli belum ditentukan** |

## 9. Sim vs kapal asli (yang belum sama)

- Posisi XY: tanpa DVL, sim memakai model gerak yang persis sama dengan fisika sim. Di kapal asli model itu belum dikalibrasi dan ada arus, jadi misi final belum bisa dipindah begitu saja.
- "Flare jatuh", "bola di drum", "magnet menempel", "panjang kabel": di sim dibaca dari wasit/plugin. Kapal asli perlu kamera, sensor hall, dan encoder winch.
- Kualifikasi kapal asli: `auv_real` (lihat `../Command-Kapal.md`, bagian ROS 2).
