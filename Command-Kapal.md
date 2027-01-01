# Cara Run KAPAL — daftar command

Semua `--send` menggerakkan motor: kapal diikat/di kolam, **kill switch dipegang**. Ketik `jalankan` bila diminta.
**Ctrl-C** = netral + disarm. Failsafe Pixhawk: perintah Jetson putus > 3 s → disarm (`FS_PILOT_INPUT=2`).
Switch pin 31 (switch biasa + magnet, **seri**): pin **HIGH = ARM**, **LOW (tertutup ke GND) = DISARM**. Tidak aman-gagal: kabel putus = ARM, cek kabel dulu!

## 0. Persiapan

```bash
cd ~/AUV && git push origin main            # laptop
ssh auv-wifi                                # WiFi roverhyd; cadangan: ssh aero@192.168.2.2
cd ~/AUV && git pull                        # Jetson
PX=$(ls /dev/serial/by-id/*)                # port Pixhawk
VV=~/AUV/.venv-vehicle/bin/python           # venv alat uji
VJ=~/AUV/vision-test/.venv-jetson/bin/python  # venv kamera + autonomy
tmux                                        # jalankan misi di tmux: ssh putus, skrip tetap jalan
```

Sebelum uji (pesan dosen: **selalu backup parameter Pixhawk** — dikerjakan Claude, hanya baca):
`~/AUV/param-backups/pixhawk-<waktu>.parm` (Jetson) + `logs/param-backups/` (laptop).

Cek cepat (tidak menggerakkan apa pun; jangan bersamaan dengan skrip misi):
```bash
pgrep -af mavproxy                          # harus jalan
systemctl is-active auv-video.service       # harus inactive (sudo systemctl stop auv-video)
ls /dev/v4l/by-id/ | grep index0            # kamera ada
cd ~/AUV/autonomy && python3 auv_autonomy/arm_switch.py   # ARM/OFF ikut switch, Ctrl-C
~/AUV/.venv-vehicle/bin/python ~/AUV/autonomy/monitor_depth.py   # depth Bar30 + mode, baca saja (boleh bersamaan dengan run.py)
python3 heartbeat_test.py                   # HEARTBEAT + mode terbaca
```

WiFi cepat (Jetson; power save iwlwifi bikin SSH lambat/tersendat):
```bash
iw dev                                      # nama interface (Jetson: wlP1p1s0)
iw dev wlP1p1s0 get power_save                 # cek: harus "off"
sudo iw dev wlP1p1s0 set power_save off        # langsung, hilang setelah reboot
nmcli -t -f NAME,TYPE con show --active     # nama profil WiFi (mis. roverhyd)
sudo nmcli con modify roverhyd 802-11-wireless.powersave 2   # permanen (2 = off)
sudo nmcli con up roverhyd                  # terapkan (SSH putus sebentar)
```
Sambung ulang cepat (31 Des, terpasang di Jetson): NetworkManager memblokir autoconnect 300 s setelah WiFi gagal, dan scan awal boot bisa 90 s.
`wifi-watchdog.service` (`/usr/local/bin/wifi-watchdog`) memindai ulang dan menyambung tiap 5 s saat terputus; uji 31 Des: putus → tersambung lagi ±5 s; setelah boot tersambung di detik 15,8 (dulu 117). `force-pcie-wifi.sh` (cron @reboot) kini hanya reset kartu bila `wlP1p1s0` tidak muncul (backup `.bak`).
Cek: `systemctl is-active wifi-watchdog`, `journalctl -t wifi-watchdog`. Cabut: `sudo systemctl disable --now wifi-watchdog`.

Laptop `~/.ssh/config` di blok `Host auv-wifi`: `ServerAliveInterval 2` dan `ServerAliveCountMax 3` (putus cepat terdeteksi → ssh ulang).

## 1. Video SAUVC (tenggat 20 Des 23:59 AoE)

Syarat: 40–45 s; tanpa tether ≥ 20 s: **menyelam → lurus → putar 180° searah jarum jam → kembali**; kill switch ditekan di bawah air → semua thruster berhenti.

```bash
cd ~/AUV/autonomy
M=naik:-300:3,maju:500:13,putar:180:20,maju:500:4,naik:300:4
$VV video_run.py --steps $M                       # 1. simulasi: cetak timeline, motor diam
$VV video_run.py --steps putar:180:20 --send      # 2. uji putar 180° kompas dulu
$VV video_run.py --steps $M --send                # 3. misi video
$VV video_run.py --steps $M --wait-switch --send  # 3b. sama, mulai saat switch ON
```

- Langkah `gerak:level:detik`: `maju`, `samping`, `naik` (− = turun), `diam`; level −500…500 (500 = netral+100 µs; level 300 terlalu lemah untuk motor vertikal).
- `maju`/`naik` = stick saja, **persis joystick QGC** (ArduSub ALT_HOLD menahan kedalaman + heading). `putar:<derajat>:<batas detik>` = satu-satunya yang memakai loop heading Jetson (kompas, searah jarum jam). Cadangan tanpa kompas: `putarw:300:12`.
- Sebelum ke air: putar kapal searah jarum jam dengan tangan → heading harus **naik**.
- Hasil langkah 2: `putar selesai` = OK · TIMEOUT dan baru sedikit berputar → naikkan `HEADING_R_MAX` (`pixhawk_link.py`, kini 200) · berosilasi / berputar terus → **STOP**, lapor.

## 2. Autonomy gate (kamera → kontrol)

```bash
cd ~/AUV/autonomy
GATE="--engine ~/AUV/vision-test/reports/jetson-export-gate-mix-320-fp16-v2 --threshold 0.5"
DEV="--device udpin:127.0.0.1:14551"
$VJ run.py --seconds 20 $GATE --view 8090                  # kamera saja: harus "ikut gate@...", motor diam
$VJ run.py --view 8090 --send $DEV $GATE                   # ikut gate sampai switch OFF / Ctrl-C
$VJ run.py --send $DEV $GATE --speed 0 --shift 0 --gate-gain 0 --seconds 60   # ALT_HOLD netral murni
$VJ run.py --qual --depth 0.5 --view 8090 --send $DEV $GATE  # KUALIFIKASI: selam 0,5 m → gate → U-turn → gate → berhenti
$VJ run.py --qual --depth 0.5 --view 8090 --send --repeat $DEV $GATE  # sama, berulang: switch OFF = stop+disarm, ON = mulai lagi; Ctrl-C keluar
```

- Lihat kamera dari laptop (hapus dulu port 8090 di tab PORTS VS Code), tunnel sambung ulang sendiri:
  `while true; do ssh -N -o ServerAliveInterval=2 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes -L 8090:127.0.0.1:8090 auv-wifi; sleep 1; done` → `http://localhost:8090` (gambar tampil sejak sebelum ARM, coba ulang otomatis saat WiFi putus).
- Jangan `--qual` di darat (langsung menyelam 0,5 m, vertikal penuh ≤ 20 s). Uji darat: `--speed 0 --seconds 10`.
- Rekaman otomatis: `~/AUV/logs/run-<waktu>.mp4` (`--no-record` untuk mematikan); salin: `scp auv-wifi:AUV/logs/run-*.mp4 ~/AUV/logs/`.
- Parameter: `--speed --shift --gate-gain --deadband --sway-dir --max-age --smooth --max-jump`; `--qual`: `--depth` (0,1–2,0 m), `--dive-push` (dorongan stick saat menyelam, default 450; 200–250 terlalu lemah), `--pass-s` (detik lurus setelah gate hilang, default 4).
- Kualifikasi (rulebook): start menyentuh dinding, gate ±10 m (150 cm lebar, ±100 cm dalam, tiang oranye), lewat penuh → U-turn → lewat lagi; tanpa muncul ke permukaan, menyentuh dasar/dinding/gate.
- Gate sering `tolak: post_colour_dull` → ambang saturasi `post_colour_ok` (120) di `perception.py` perlu diturunkan dari rekaman kolam.

## 3. Uji motor (tanpa kamera)

```bash
cd ~/AUV
$VV tools/thruster_bench.py $PX --send --arm --channels 1 --delta 50     # satu motor (1–7), ±400 µs, maks 10 s
$VV tools/motion_bench.py $PX --axis maju --level 500 --seconds 10 --send   # maju/naik/putar/samping, −500…500
```

## 4. Log & stabilitas ALT_HOLD

```bash
ls -t ~/AUV/logs | head -3                                            # tlog tiap skrip PixhawkLink
$VV ~/AUV/tools/tlog_report.py ~/AUV/logs/<file>.tlog                 # SD roll/pitch/depth, pengirim, per ARM
$VV ~/AUV/tools/tlog_report.py ~/AUV/mav.tlog                         # log MAVProxy (QGC)
```

- Jetson hanya mengirim MANUAL_CONTROL 20 Hz (satu pengirim, seperti joystick QGC; QGC = 255/190, Jetson = 255/191).
- Uji A/B: QGC netral 60 s vs Jetson netral 60 s → SD Jetson ≤ 1,5× QGC.

## 5. Masalah umum

| Gejala | Tindakan |
|---|---|
| ESC beep terus | Kabel ESC di MAIN OUT 1–7 (sinyal bawah, ground atas) |
| `Gagal mengubah mode ke ALT_HOLD` | Bar30 tidak terbaca: cek kabel, reboot Pixhawk |
| `kamera ... tidak bisa dibuka` | `fuser /dev/video0` → hentikan proses itu |
| `PixhawkLink lain sedang berjalan` | Hentikan skrip lain / `auv-video.service` |
| `No route to host` | Cek WiFi roverhyd atau Ethernet `192.168.2.2` |
| SSH lambat / tersendat di kolam | `iw dev wlP1p1s0 get power_save` harus `off` (lihat §0 WiFi cepat); antena di atas air |
| Jetson `git pull` ditolak (`mav.parm`) | `cp mav.parm ~/mav.parm.bak && git checkout -- mav.parm && git pull` |

Kalibrasi (10 Des): firmware `CUSTOM_7T` (`FRAME_CONFIG=7`) menukar sway/yaw; dikoreksi di `pixhawk_link.py` (`Y_FROM, R_FROM`), termasuk loop heading. Motor N = MAIN OUT N.

Lainnya: model arena-v3 (9 kelas), autostart `auv-video.service`, Gazebo `video_run_sim.py` → lihat riwayat git file ini (`git log -p Command-Kapal.md`).

## ROS 2 + MAVROS (auv_real) — pengganti run.py, belum lulus uji kolam

Sekali di Jetson (perlu sudo):
```bash
sudo apt install -y ros-humble-mavros ros-humble-mavros-extras
sudo /opt/ros/humble/lib/mavros/install_geographiclib_datasets.sh
cd ~/AUV/ros2_ws && source /opt/ros/humble/setup.bash && colcon build --symlink-install --packages-select auv_real
```
Tiap terminal: `source /opt/ros/humble/setup.bash && source ~/AUV/ros2_ws/install/setup.bash`
```bash
ros2 launch auv_real qual.launch.py                                   # kering: MAVROS + kamera + misi, tidak pernah ARM
ros2 launch auv_real qual.launch.py camera:=$HOME/AUV/logs/video_test.mp4 # vision dari rekaman
ros2 launch auv_real qual.launch.py send:=true depth:=0.35            # kolam: switch ON = ARM + misi, OFF = stop + DISARM
ros2 launch auv_real qual.launch.py send:=true depth:=0.35 turn_s:=40.0   # kalau kapal putar lambat: turn_s ≈ 180° / laju putar (°/s) + 5 s
# BELUM DIUJI KOLAM: final tabrak flare (bearing kamera, tanpa peta). Butuh engine arena-v3 (model render, lihat catatan validasi).
ros2 launch auv_real qual.launch.py task:=flare order:=yellow_flare,blue_flare,red_flare engine:=$HOME/AUV/vision-test/reports/jetson-export-arena-v3   # kering dulu (send:=false)
ros2 topic echo /auv/state          # DIVE / QUAL:CRUISE:0 / ...
ros2 topic echo /mavros/state       # connected, mode ALT_HOLD, armed
ros2 bag record /auv/state /auv/depth /auv/cmd_vel /auv/detections /auv/image/compressed /mavros/state
```
Jangan jalankan run.py bersamaan: keduanya memakai port 14551.
