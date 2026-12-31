# Cara Running Simulator SAUVC 2027

Riwayat hasil uji: [RIWAYAT-SIM.md](RIWAYAT-SIM.md). Hanya satu simulator sekaligus.

## 0. Setiap terminal

```bash
cd ~/AUV/ros2_ws
export ROS_DOMAIN_ID=86 IGN_PARTITION=sauvc_practice
```

## 1. Build (sekali / setelah kode berubah)

```bash
bash tools/ros.sh build --symlink-install
```

## 2. Misi + GUI

```bash
# Kualifikasi (lane 1/2/3)
bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=qualification autonomous:=true vehicle_model:=dynamic lane:=1
```
```bash
# Kualifikasi, air kolam SAUVC
bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=qualification autonomous:=true vehicle_model:=dynamic lane:=1 conditions_file:="$PWD/src/sauvc_sim/config/water-sauvc.json"
```
```bash
# ARENA drum biru
bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=finals autonomous:=true vehicle_model:=dynamic flare_order:=B-R-Y
```
```bash
# ARENA drum pinger (sim saja; kapal asli tanpa hydrophone)
bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=finals autonomous:=true vehicle_model:=dynamic prefer_pinger:=true
```
```bash
# ARENA manual, extended (vision: drum biru + magnet)
# (scene_variant:=2 = flare diacak jauh)
bash tools/ros.sh launch sauvc_sim arena.launch.py edition:=2027 arena:=finals autonomous:=false extended:=true vehicle_model:=dynamic scene_variant:=1 blue_drum:=3 pinger_drum:=4 flare_order:=Y-B-R
```

Opsional di akhir launch: `surface_hold:=true` · `conditions_file:="$PWD/src/sauvc_sim/config/water-light.json"`

## 3. Kamera (terminal baru)

```bash
bash tools/ros.sh python tools/pov_viewer.py front
```
```bash
bash tools/ros.sh python tools/pov_viewer.py bottom
```

## 4. Trial video kapal

```bash
# Terminal 1
bash tools/ros.sh launch sauvc_sim arena.launch.py vehicle_model:=dynamic perception:=false
```
```bash
# Terminal 2
M=naik:-300:3,maju:500:13,putar:180:20,maju:500:4,naik:300:4
bash tools/ros.sh python tools/video_run_sim.py --steps $M
```

## 5. Uji otomatis (tanpa jendela, hasil JSON, aman RAM)

```bash
# Magnet extended vision-only, seperti kapal asli (±10 menit). Ganti NAMA. Tambah --prefer-pinger untuk drum pinger.
o=evidence/NAMA && mkdir -p $o && ROS_DOMAIN_ID=87 IGN_PARTITION=sauvc_qcur bash tools/sim_safe.sh bash tools/ros.sh python tools/check_arena.py --vehicle-model dynamic --conditions evidence/magnet-1217b-a-pinger-91/a-pinger-91-conditions.json --output $o/a-pinger-91.json --extended --scene-variant 1 --blue-drum 3 --pinger-drum 4 --order Y-B-R > $o/console.log 2>&1
```
```bash
# Uji retry magnet: nyala pertama sengaja luput (SAUVC_MAGNET_MISSES=N). Ganti NAMA.
o=evidence/NAMA && mkdir -p $o && SAUVC_MAGNET_MISSES=1 bash tools/sim_safe.sh bash tools/ros.sh python tools/check_arena.py --vehicle-model dynamic --conditions evidence/magnet-1217b-a-pinger-91/a-pinger-91-conditions.json --output $o/a-pinger-91.json --extended --scene-variant 1 --blue-drum 3 --pinger-drum 4 --order Y-B-R > $o/console.log 2>&1
```
```bash
# Kualifikasi berulang
bash tools/sim_safe.sh bash tools/ros.sh python tools/check_reliability.py --suite qualification --output evidence/reliability-$(date +%m%d-%H%M)
```
```bash
# Kualifikasi + GUI
run=$(mktemp -d evidence/qual-XXXXXX) && bash tools/ros.sh python tools/check_qualification.py --edition 2027 --vehicle-model dynamic --gui --pov --lane 1 --output $run/check.json
```
```bash
# ARENA + GUI
run=$(mktemp -d evidence/arena-XXXXXX) && bash tools/ros.sh python tools/check_arena.py --edition 2027 --vehicle-model dynamic --gui --pov --output $run/arena.json
```

Lulus = `passed: true` di JSON. Prioritas CPU normal: awali dengan `SIM_NICE=0`. Batas RAM: `SIM_MEM=7G`.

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
| POV kosong | `bash tools/ros.sh topic info /sauvc/perception/front/image_annotated` |
| `stale_front/bottom/sensors` | pastikan satu simulator; coba `SIM_NICE=0` |
| `magnet_no_capture` | bola tak tertangkap (3× coba) |
| `ign-1 process has died` saat startup (regresi) | bug Gazebo; regresi otomatis ulang sekali, bukti di `<output>/ign-crash/` |
| `payload_not_inside_selected_drum` (pinger) | build ulang (perbaikan 22 Des); kalibrasi `PINGER_Z` di `src/sauvc_sim/sauvc_sim/acoustics.py` |
| Penalti sentuh drum saat ambil ulang | naikkan `MAGNET_HOVER` di `src/sauvc_sim/sauvc_sim/vehicle_geometry.py` |
| `launch` tidak berhenti setelah DONE | normal, tekan Ctrl-C |

## 8. Knob ukuran kapal asli (`src/sauvc_sim/sauvc_sim/vehicle_geometry.py`)

| Knob | Isi |
|---|---|
| `HULL_MIN` / `HULL_MAX` | batas hull (m, dari mesh); **31 Des: ukuran asli 48 × 40,5 × 20 cm** (mesh diskala) |
| `MAGNET_WINCH_Z` | tinggi winch (dasar hull) — posisi keluar kabel asli belum diukur |
| `MAGNET_MAX` | panjang kabel maks (juga `kWinchMax` di `contact_monitor.cc`) — asli belum diukur, sim 0,6 m |
| `MAGNET_HOVER` | celah dasar hull di atas bibir drum |
| `BOTTOM_CAMERA_POSITION` | posisi kamera bawah (hadap bawah; tempat di kapal asli belum ditentukan) |
