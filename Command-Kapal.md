# Cara Run KAPAL — daftar command

Semua perintah `--send` menggerakkan motor: kapal diikat, kill dipegang. Ketik `jalankan` (dan `ya` bila diminta).
**Ctrl-C** kapan saja = motor netral + disarm.

## git push di Laptop
```bash
cd ~/AUV && git push origin main
```
## git pull di Jetson
```bash
cd ~/AUV && git pull origin main
```


## 0. Masuk Jetson

```bash
ssh auv-wifi                 # WiFi roverhyd; cadangan Ethernet: ssh aero@192.168.2.2
cd ~/AUV && git pull
PX=$(ls /dev/serial/by-id/*)                 # port Pixhawk
VV=~/AUV/.venv-vehicle/bin/python            # venv alat uji
VJ=~/AUV/vision-test/.venv-jetson/bin/python # venv kamera + autonomy
```

## 1. Uji satu motor (`thruster_bench.py`)

```bash
cd ~/AUV
$VV tools/thruster_bench.py $PX                                                  # simulasi
$VV tools/thruster_bench.py $PX --send --arm --channels 1 --delta 50             # motor 1, 1550 µs, 1,5 s
$VV tools/thruster_bench.py $PX --send --arm --delta 50                          # motor 1–7 bergiliran
$VV tools/thruster_bench.py $PX --send --arm --channels 3 --delta 100 --seconds 5   # motor 3, 1600 µs, 5 s
$VV tools/thruster_bench.py $PX --send --arm --channels 6 --delta -100 --seconds 2  # motor 6 arah balik, 1400 µs
```

`--channels` 1–7 · `--delta` −400…400 µs dari 1500 (negatif = balik) · `--seconds` maks 10

## 2. Uji gerak lewat Pixhawk (`motion_bench.py`)

```bash
cd ~/AUV
$VV tools/motion_bench.py $PX --axis maju                                  # simulasi
$VV tools/motion_bench.py $PX --axis maju    --level 500 --seconds 10 --send
$VV tools/motion_bench.py $PX --axis naik    --level 500 --seconds 10 --send
$VV tools/motion_bench.py $PX --axis putar   --level 500 --seconds 10 --send   # searah jarum jam
$VV tools/motion_bench.py $PX --axis samping --level 500 --seconds 10 --send   # sway kanan
$VV tools/motion_bench.py $PX --axis maju    --level -300 --seconds 5 --send   # mundur
```

`--axis` maju/naik/putar/samping · `--level` −500…500 (500 ≈ 1600 µs; negatif = mundur/turun/kiri) · `--seconds` maks 10

## 3. Autonomy (kamera → gate → kontrol)

```bash
cd ~/AUV/autonomy
$VJ run.py --seconds 30 --view 8090            # simulasi: cetak deteksi + perintah, motor diam
$VJ run.py --seconds 30 --view 8090 --send --device udpin:127.0.0.1:14551   # sungguhan (lewat MAVProxy, pindah ke ALT_HOLD): ketik jalankan, switch pin 31 OFF lalu ON = ARM, OFF = berhenti+disarm
$VJ run.py --seconds 30 --view 8090 --engine ~/AUV/vision-test/reports/jetson-export-gate-mix-320-fp16-v1 --threshold 0.5   # model gate baru (16 Des: render+lab+Roboflow, input 320; di kamera kapal 1 kotak stabil)
$VJ run.py --seconds 30 --view 8090 --engine ~/AUV/vision-test/reports/jetson-export-gate-mix-320-fp16-v2 --threshold 0.5   # model gate v2 (17 Des: + data Roboflow v2; frame miring fisheye 0,68 -> 0,90, 14 ms/frame)
$VJ run.py --seconds 30 --no-verify            # tanpa verifier tiang oranye (perbandingan)
$VJ run.py --seconds 30 --speed 0.2 --gate-gain 0.4 --smooth 0.2   # atur parameter
```

Lihat kamera dari **laptop** (terminal lain), lalu buka `http://localhost:8090`:

```bash
ssh -L 8090:127.0.0.1:8090 auv-wifi
```

Parameter: `--speed` `--shift` `--gate-gain` `--deadband` `--sway-dir` `--max-age` `--smooth` `--max-jump` (lihat `autonomy/README.md`).

## 3b. Trial video (hitungan waktu, tanpa kamera)

Di Jetson (`ssh auv-wifi`). Langkah `gerak:level:detik`: maju, samping, putar (+ = searah jarum jam), naik (− = turun, + = ke permukaan), diam. Mode ALT_HOLD (otomatis): `naik` = laju naik/turun lalu kedalaman ditahan Pixhawk; `--down` harus 0, atau pakai `--depth-target <m>`.
Urutan video (sudah dicoba di Gazebo, 36 s): menyelam 3 s → maju 13 s → putar 180° 12 s → maju 4 s → naik 4 s.

## Level
Level adalah kekuatan perintah gerak, seperti seberapa jauh joystick didorong. Skalanya −1000 sampai +1000. Di video_run.py dibatasi −500..+500 supaya aman.

0 = diam (netral).
+ = maju, geser kanan, putar searah jarum jam, atau naik.
− = mundur, geser kiri, putar berlawanan jarum jam, atau turun.

maju:300 → x = 300.
putar:180:20 → putar 180° searah jarum jam berbasis kompas (target per 90°, batas 20 s); koreksi heading lewat kanal y (mixer). `maju` ikut menahan heading.
naik:-300 → z = 500 + (−300 / 2) = 350. Untuk sumbu vertikal, 500 adalah netral.
Karena mixer membagi perintah ke beberapa motor, level 300 hanya menghasilkan selisih kecil di tiap motor. Contohnya tadi: motor 5 dan 6 hanya mendapat sekitar ±26 µs dari netral 1500, sehingga belum berputar. Baru di level 500 semua motor vertikal berputar.

```bash
VV=~/AUV/.venv-vehicle/bin/python; cd ~/AUV/autonomy
M=naik:-300:3,maju:500:13,putar:180:20,maju:500:4,naik:300:4   # putar:<derajat searah jarum jam>:<batas detik>, berbasis kompas

$VV video_run.py --steps $M                   # 1. simulasi: cetak timeline, motor diam
$VV video_run.py --steps putar:180:20 --send     # 2. uji putar 180° kompas: cetak 'putar selesai' + heading target vs terbaca
#    hasil uji 2: 'putar selesai' = OK | TIMEOUT baru sedikit berputar = naikkan HEADING_R_MAX (pixhawk_link.py, kini 200)
#    | berosilasi / berputar terus = STOP (tanda/gain salah), lapor. Cadangan tanpa kompas: ganti putar:180:20 -> putarw:300:12
#    Sebelum ke air: cek tanda kompas tanpa arm — putar kapal searah jarum jam dengan tangan, heading harus NAIK.
#    Jalankan di tmux di Jetson (ssh putus tak menghentikan skrip); FS_PILOT_INPUT=2: perintah putus >3 s -> Pixhawk disarm.
$VV video_run.py --steps $M --send            # 3. misi video (ketik 'jalankan')
$VV video_run.py --wait-switch                            # 4. uji kabel switch pin 31: lepas=tunggu, tekan=terbaca
$VV video_run.py --steps $M --wait-switch --send   # 5. misi mulai saat switch ditekan

# fix
cd ~/AUV/autonomy
M=naik:-500:3,maju:500:13,putar:180:20,maju:500:4,naik:500:4
$VV video_run.py --steps $M --down 0 --send

# autostart saat boot (sekali per boot, tunggu switch). Langkah ada di ExecStart autonomy/auv-video.service
sudo cp ~/AUV/autonomy/auv-video.service /etc/systemd/system/ && sudo systemctl daemon-reload
sudo systemctl enable --now auv-video     # aktifkan (hanya setelah switch + pull-up 10k terpasang)
sudo systemctl disable --now auv-video    # matikan (saat di darat / dikerjakan)
journalctl -u auv-video -f                # lihat log
```

Gazebo (laptop), lihat urutan sebelum ke kolam:

```bash
cd ~/AUV/ros2_ws && bash tools/ros.sh launch sauvc_sim arena.launch.py vehicle_model:=dynamic perception:=false
# terminal lain:
cd ~/AUV/ros2_ws && bash tools/ros.sh python tools/video_run_sim.py --steps naik:-300:3,maju:500:13,putar:180:12,maju:500:4,naik:300:4 --switch-after 5
```

Kapal asli + Gazebo bersamaan (laptop; Gazebo meniru tiap langkah yang dicetak kapal, ikut menunggu switch):

```bash
cd ~/AUV/ros2_ws && bash tools/ros.sh launch sauvc_sim arena.launch.py vehicle_model:=dynamic perception:=false
# terminal lain (ketik 'jalankan' di sini):
cd ~/AUV/ros2_ws && ssh -t auv-wifi 'cd ~/AUV/autonomy && ~/AUV/.venv-vehicle/bin/python video_run.py --steps naik:-300:3,maju:500:13,putar:180:20,maju:500:4,naik:300:4 --send' | bash tools/ros.sh python tools/video_run_sim.py --follow
```

## 3c. Log uji ALT_HOLD (otomatis)

Setiap skrip yang memakai `PixhawkLink` merekam `~/AUV/logs/<skrip>-<waktu>.tlog` (pesan Pixhawk + perintah skrip; jalurnya dicetak `LOG: ...`).

```bash
ls -t ~/AUV/logs | head -3                                                     # log terbaru
~/AUV/.venv-vehicle/bin/python ~/AUV/tools/tlog_report.py ~/AUV/logs/<file>.tlog   # kedalaman/heading vs target per ARM
scp auv-wifi:AUV/logs/<file>.tlog ~/AUV/logs/                                    # salin ke laptop (tidak di-commit)
```

### ALT_HOLD dari Jetson = jalur joystick QGC (PixhawkLink baru)
- Jetson hanya mengirim **MANUAL_CONTROL 20 Hz** (+ heartbeat GCS 1 Hz) dari satu thread, seperti joystick QGC. **Tidak ada** SET_ATTITUDE_TARGET / SET_POSITION_TARGET: di ArduSub 4.1 keduanya mengganti jalur kontrol ALT_HOLD.
- `set_depth_target()` / `send_heading_target()` / `send_auto()` mencapai target lewat stick z/r. Di dalam deadband (0,05 m, 3°) stick netral dan ALT_HOLD menahan sendiri. Knob: `link.depth_kp`, `link.depth_z_min`, `link.depth_z_max`, `link.heading_kp` (atur setelah uji kolam).
- Pemanggil macet > 0,5 s → netral otomatis.
- **Satu pengirim**: PixhawkLink kedua di Jetson langsung gagal ("PixhawkLink lain sedang berjalan"). Sebelum uji, pastikan tidak ada pengirim lain:
```bash
systemctl is-active auv-video.service       # harus inactive saat uji manual; sudo systemctl stop auv-video.service
ps aux | grep -E "python|mavproxy" | grep -v grep
```
- Log membedakan pengirim: QGC = 255/190, Jetson = 255/191. `tlog_report.py` menulis "LEBIH DARI SATU PENGIRIM" bila keduanya mengirim di segmen yang sama.

### Uji A/B di kolam (izin uji gerak, kill switch dipegang)
1. QGC ALT_HOLD, stick netral 60 s (log MAVProxy `~/AUV/mav.tlog`).
2. QGC ditutup. Jetson ALT_HOLD **hanya netral** 60 s, mis. `alt_hold_only_gpio.py` (log `~/AUV/logs/`).
3. Jetson: depth 0,3 → 0,6 m (`depth_target_gpio.py` / `test_target.py`).
4. Jetson: tahan heading, putar 90°, lalu surge kecil (`alt_hold_combined_gpio.py`).
Bandingkan baris "stabilitas (SD)" `tlog_report.py` antar-run: SD roll/pitch/depth Jetson-netral harus ≤ 1,5× QGC-netral. Kalau langkah 2 sudah tidak stabil, sebabnya bukan hukum kontrol: cek pengirim lain dan parameter.

## 3e. Uji kolam: ALT_HOLD netral + ikut gate (kamera)
Kill switch dipegang, satu orang di tepi kolam. Kapal di air, gate kualifikasi di depan ±2–4 m. Tidak ada orang tepat di depan kamera.
Switch pin 31 pada semua `--send`: ketik `jalankan`, switch OFF, lalu ON = ARM. OFF = netral + DISARM.
`run.py` jalan **tanpa batas waktu** (kecuali `--seconds N`) sampai switch OFF / Ctrl-C, dan selalu merekam `~/AUV/logs/run-<waktu>.mp4` (kamera + kotak + perintah, 960×540, 10 fps waktu nyata; `--no-record` untuk mematikan). Salin ke laptop: `scp auv-wifi:AUV/logs/run-*.mp4 ~/AUV/logs/`.
```bash
# Jetson, sekali sebelum uji
cd ~/AUV/autonomy; VJ=~/AUV/vision-test/.venv-jetson/bin/python
GATE="--engine ~/AUV/vision-test/reports/jetson-export-gate-mix-320-fp16-v1 --threshold 0.5"
DEV="--device udpin:127.0.0.1:14551"
pgrep -af mavproxy                                          # harus jalan
systemctl is-active auv-video.service                       # harus inactive
ls /dev/v4l/by-id/ | grep index0                            # kamera ada
python3 -m auv_autonomy.arm_switch                          # OFF/ARM ikut switch, Ctrl-C

# 0. Kamera saja di air (motor diam): gate harus "1 det, ikut gate@...", bukan "tolak: ..."
$VJ run.py --seconds 20 $GATE --view 8090

# 1. QGC ALT_HOLD, stick netral 60 s (QGC buka, Jetson tidak mengirim). Log: ~/AUV/mav.tlog
# 2. QGC ditutup. Jetson ALT_HOLD netral murni 60 s (maju/sway/yaw = 0)
$VJ run.py --seconds 60 --send $DEV $GATE --speed 0 --shift 0 --gate-gain 0
# 3. Ikut gate pelan, 15 s. Mulai dengan gate di tengah, ulangi dengan kapal diputar ±30° dari gate
$VJ run.py --seconds 15 --send $DEV $GATE --view 8090
# 4. Bila 3 benar: lebih lama/lebih cepat
$VJ run.py --seconds 30 --send $DEV $GATE --view 8090 --speed 0.2

# Sesudah tiap run: ringkasan per ARM (SD roll/pitch/depth, pengirim, perintah)
ls -t ~/AUV/logs | head -3
~/AUV/.venv-vehicle/bin/python ~/AUV/tools/tlog_report.py ~/AUV/logs/<file>.tlog   # run 2–4
~/AUV/.venv-vehicle/bin/python ~/AUV/tools/tlog_report.py ~/AUV/mav.tlog           # run 1 (QGC)
```
Lulus:

- Run 2: SD roll/pitch/depth ≤ 1,5× run 1 (QGC). Pengirim hanya 255/191.
- Run 3: heading berubah ke arah gate (gate di kanan → heading naik), yaw mengecil saat gate di tengah, gate hilang → netral.

Kalau gate di air sering `tolak: post_colour_dull`, ambang saturasi tiang (120, `post_colour_ok` di `perception.py`) perlu diturunkan dari rekaman kolam. Simpan beberapa frame dari viewer atau `--view`.

## 3d. Model ARENA (arena-v3, 9 kelas) di Jetson
`vision-test/` tidak ada di git, jadi file dikirim lewat scp. Bundle: bobot arena-v3 + `vision_preprocessing.py` (multi-kelas) + `export_yolo.py` (`--weights`).
```bash
# Laptop
scp ~/AUV/vision-test/reports/arena-v3-jetson.tar.gz auv-wifi:~/
# Jetson: cadangkan dua file lama dulu, lalu ekstrak dan ekspor TensorRT FP16 (±10 menit, tidak menggerakkan kapal)
cd ~/AUV/vision-test && tar czf ~/vision-backup-$(date +%H%M).tgz benchmark/vision_preprocessing.py jetson/export_yolo.py
tar xzf ~/arena-v3-jetson.tar.gz
cd jetson && python3 export_yolo.py --model yolov8n --weights ../YOLOv8/runs/arena-v3/weights/best.pt --output ../reports/jetson-export-arena-v3
# Autonomy dengan model arena (simulasi, tanpa --send): suar = orange_flare, kelas lain memakai namanya
cd ~/AUV/autonomy && python3 run.py --engine ~/AUV/vision-test/reports/jetson-export-arena-v3 --view 8090
```
Model dilatih hanya dari render Gazebo; ambang `--threshold 0.25` belum dipilih dari video kolam. Cek dulu di viewer sebelum `--send`.

## 4. Cek sensor (pasif, tidak menggerakkan apa pun)

```bash
cd ~/AUV
$VV tools/request_rates.py $PX                        # minta IMU 20 Hz + tekanan 10 Hz (ulang setelah reboot)
$VV tools/sensor_adapter_passive.py $PX --seconds 15  # IMU + kedalaman siap?
```

Cek switch dan link Pixhawk (jangan jalankan bersamaan dengan skrip uji/misi):

```bash
cd ~/AUV/autonomy
python3 auv_autonomy/arm_switch.py     # gerakkan switch pin 31: GND = ARM, lepas = OFF; Ctrl+C untuk berhenti
python3 heartbeat_test.py              # HEARTBEAT + mode terbaca; Ctrl+C untuk berhenti
```

## 5. Masalah umum

| Gejala | Command / tindakan |
|---|---|
| ESC beep berulang terus | Kabel ESC di MAIN OUT 1–7 (MAIN 1 = port ke-7 dari kanan), sinyal baris bawah, ground baris atas |
| `Arm motors before testing motors.` | Tambah `--arm` |
| `kamera ... tidak bisa dibuka` | `fuser /dev/video0` → hentikan proses itu (Ctrl-C di terminalnya) |
| `mode Pixhawk ..., harus MANUAL` | Set mode MANUAL di QGroundControl |
| `No route to host` | Cek WiFi `roverhyd`, Jetson menyala, atau pakai Ethernet `192.168.2.2` |

Catatan kalibrasi (10 Des 2026): firmware `CUSTOM_7T` menukar sumbu sway/yaw; dikoreksi di
`autonomy/auv_autonomy/pixhawk_link.py` (`Y_FROM, R_FROM`). Motor N = MAIN OUT N.


cd ~/AUV/autonomy && ~/AUV/vision-test/.venv-jetson/bin/python run.py --view 8090 --send --device udpin:127.0.0.1:14551 --engine ~/AUV/vision-test/reports/jetson-export-gate-mix-320-fp16-v2 --threshold 0.5