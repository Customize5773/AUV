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
$VJ run.py --seconds 30 --view 8090 --send     # sungguhan
$VJ run.py --seconds 30 --no-verify            # tanpa verifier tiang oranye (perbandingan)
$VJ run.py --seconds 30 --speed 0.2 --gate-gain 0.4 --smooth 0.2   # atur parameter
```

Lihat kamera dari **laptop** (terminal lain), lalu buka `http://localhost:8090`:

```bash
ssh -L 8090:127.0.0.1:8090 auv-wifi
```

Parameter: `--speed` `--shift` `--gate-gain` `--deadband` `--sway-dir` `--max-age` `--smooth` `--max-jump` (lihat `autonomy/README.md`).

## 3b. Trial video (hitungan waktu, tanpa kamera)

Langkah `gerak:level:detik`. Gerak: maju, samping, putar (+ = searah jarum jam), naik (− = turun), diam. `--down` adalah dorongan turun tetap selama misi.

```bash
cd ~/AUV/autonomy
$VV video_run.py                                   # simulasi: cetak timeline
$VV video_run.py --send                            # sungguhan (ketik 'jalankan')
$VV video_run.py --steps putar:300:6 --down 0 --send   # kalibrasi putar 180° saja, ubah detiknya
$VV video_run.py --steps naik:-300:3,maju:300:8,putar:300:6,maju:300:8 --down -100 --send
$VV video_run.py --wait-switch                     # uji switch start pin 31 (simulasi)
$VV video_run.py --wait-switch --send              # arm + jalan setelah switch ditekan

# autostart saat boot (sekali per boot, tunggu switch). Edit langkah di autonomy/auv-video.service
sudo cp ~/AUV/autonomy/auv-video.service /etc/systemd/system/ && sudo systemctl daemon-reload
sudo systemctl enable --now auv-video     # aktifkan        | sudo systemctl disable --now auv-video  # matikan
journalctl -u auv-video -f                # lihat log
```

## 4. Cek sensor (pasif, tidak menggerakkan apa pun)

```bash
cd ~/AUV
$VV tools/request_rates.py $PX                        # minta IMU 20 Hz + tekanan 10 Hz (ulang setelah reboot)
$VV tools/sensor_adapter_passive.py $PX --seconds 15  # IMU + kedalaman siap?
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
