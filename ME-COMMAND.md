# Uji kolam ROS 2 (Senin)

Urutan: siapkan → backup param (Claude) → uji kering → kolam. Kill switch dipegang, kapal ditali.

## 1. Laptop
```bash
cd ~/AUV && git push origin main
ssh auv-wifi            # cadangan: ssh aero@192.168.2.2
```

## 2. Jetson: update + build
```bash
cd ~/AUV && git pull && git log -1 --oneline
cd ~/AUV/ros2_ws && source /opt/ros/humble/setup.bash && colcon build --symlink-install --packages-select auv_real
```
Tiap terminal Jetson baru:
```bash
source /opt/ros/humble/setup.bash && source ~/AUV/ros2_ws/install/setup.bash
```

## 3. Jetson: cek (motor diam)
```bash
pgrep -af mavproxy                         # harus ada (output 14551 & 14552)
pgrep -af "run.py|ros2"                    # harus kosong: satu pengirim saja
systemctl is-active auv-video.service      # harus inactive; kalau aktif: sudo systemctl stop auv-video
ls /dev/v4l/by-id/ | grep index0
```
Lalu bilang ke Claude: **"backup param"** (wajib, pesan dosen). Mode Pixhawk harus ALT_HOLD.

## 4. Jetson: uji kering (tidak pernah ARM)
```bash
ros2 launch auv_real qual.launch.py                                    # kamera live
ros2 launch auv_real qual.launch.py camera:=$HOME/AUV/logs/video_test.mp4   # vision dari rekaman
```
Terminal 2 Jetson:
```bash
ros2 topic echo /mavros/state --once       # connected: true, mode ALT_HOLD
ros2 topic hz /auv/detections              # ~20 Hz
```

## 5. Jetson: kolam (switch ON = ARM + misi, OFF = stop + DISARM)
Terminal 1:
```bash
ros2 launch auv_real qual.launch.py send:=true depth:=0.35 2>&1 | tee ~/AUV/logs/ros-pool-$(date +%H%M%S).log
```
Kapal putar lambat (ABORT saat TURN)? `turn_s` ≈ 180° / laju putar (°/s) + 5 s:
```bash
ros2 launch auv_real qual.launch.py send:=true depth:=0.35 turn_s:=40.0 2>&1 | tee ~/AUV/logs/ros-pool-$(date +%H%M%S).log
```
Terminal 2 (rekam data run):
```bash
mkdir -p ~/AUV/logs/bag && cd ~/AUV/logs/bag && ros2 bag record /auv/state /auv/depth /auv/cmd_vel /auv/detections /auv/image/compressed /mavros/state
```
Terminal 3 (lihat state):
```bash
ros2 topic echo /auv/state                 # DIVE / QUAL:CRUISE / FOLLOW / PASS / TURN / DONE
```

## 6. Laptop: lihat kamera
```bash
ssh -L 8090:127.0.0.1:8090 auv-wifi        # buka http://localhost:8090
```

## 7. Rekam video DWE 1080p (opsional, sebelum misi)
```bash
CAM=/dev/v4l/by-id/usb-Sonix_Technology_Co.__Ltd._exploreHD_USB_Camera_SN00009-video-index2
mkdir -p ~/AUV/logs/video
nohup gst-launch-1.0 -e v4l2src device=$CAM ! video/x-h264,width=1920,height=1080,framerate=30/1 ! h264parse ! matroskamux ! filesink location=$HOME/AUV/logs/video/dwe-$(date +%Y%m%d-%H%M%S).mkv >/dev/null 2>&1 &
pgrep -af gst-launch                       # cek merekam
pkill -INT -f "gst-launch-1.0 -e v4l2src"  # STOP
```
Catatan: index2 (H.264) dipakai gst; camera_node pakai index0, jadi keduanya bisa jalan bersama.

## 7b. Rekam flare untuk data latih (thruster MATI, kapal DISARM)
Tujuan: model flare asli (arena-v3 hanya render) + ambang `near` tahap flare. Kapal dipegang/diikat, digeser tangan.

**Bawa:**
- [ ] 3 tiang Ø ±2,6 cm, tinggi 80 cm: merah, kuning, biru (+ 1 oranye untuk negatif/pembeda)
- [ ] Pemberat dasar tiap tiang (tiang harus tegak di dasar)
- [ ] Bola tenis/bola kecil di puncak tiang (seperti rulebook)
- [ ] Meteran / tali bertanda 0,5 m

**Rekam** (pakai perintah §7; satu file per skenario, sebut nama skenario keras-keras di awal atau catat jamnya):
- [ ] 1. Tiap warna sendiri, kapal mendekat lurus pelan dari 5 m → 0,3 m (sampai tiang keluar layar)
- [ ] 2. Sama, tapi tiang di kiri lalu di kanan tepi gambar
- [ ] 3. Kapal putar 360° di tempat, tiang di 1, 2, 4 m (uji SEARCH)
- [ ] 4. Tiga warna sekaligus, berjajar dan bertumpuk (satu di belakang yang lain)
- [ ] 5. Di kedalaman kerja 0,35 m dan dekat permukaan
- [ ] 6. Tiang disenggol sampai bola jatuh (apa yang terlihat kamera saat "flare jatuh")
- [ ] 7. Negatif: kolam tanpa tiang 60 s (garis lantai, bayangan, gate oranye)
- [ ] 8. Kondisi lain bila ada: lampu kolam berbeda, air teraduk/keruh

**Catat tiap rekaman** (jam, skenario, jarak, warna, kedalaman, kondisi air): tulis di `~/AUV/logs/video/CATATAN.txt`
```bash
echo "$(date +%H:%M) skenario=1 warna=merah jarak=5-0.3m depth=0.35 air=jernih" >> ~/AUV/logs/video/CATATAN.txt
```

**Cek setelah tiap rekaman** (file membesar = merekam):
```bash
ls -lh ~/AUV/logs/video/ | tail -3
```
Ambil ke laptop lewat §8 (`*.mkv` + `CATATAN.txt`). Frame berisi anggota tim: **jangan** unggah ke Roboflow publik tanpa persetujuan tim.

## 8. Laptop: ambil log setelah uji
```bash
mkdir -p ~/AUV/logs/pool-$(date +%Y%m%d)
scp -r 'auv-wifi:AUV/logs/ros-pool-*.log' 'auv-wifi:AUV/logs/bag' 'auv-wifi:AUV/logs/video/*.mkv' 'auv-wifi:AUV/logs/video/CATATAN.txt' ~/AUV/logs/pool-$(date +%Y%m%d)/
```
Lalu bilang ke Claude: **"cek log uji kolam"**.

## Cadangan: run.py lama (jangan bersamaan dengan ROS 2, sama-sama port 14551)
```bash
cd ~/AUV/autonomy && VJ=~/AUV/vision-test/.venv-jetson/bin/python
GATE="--engine $HOME/AUV/vision-test/reports/jetson-export-gate-mix-320-fp16-v3 --threshold 0.5"
$VJ run.py --qual --depth 0.35 --view 8090 --send --device udpin:127.0.0.1:14551 $GATE
```
