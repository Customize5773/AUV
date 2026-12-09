# Checklist uji hardware malam ini (Jetson + Pixhawk)

Tanggal: 8 Desember 2026 · Bahasa: Indonesia · Cetak/simpan offline sebelum chat terputus.

**Aturan keras:** semua langkah 1–6 **pasif** (hanya membaca). Jangan arm, jangan gerakkan motor, jangan ubah parameter. Langkah 7 (thruster di meja) **hanya setelah pengguna berkata "izin uji thruster"**, baling-baling **dilepas**.

## 0. Isi dulu (ubah bila berbeda dari rencana)

| Item | Rencana | Nilai sebenarnya |
|---|---|---|
| Sensor kedalaman | Bar30, terbaca sebagai `SCALED_PRESSURE2` | |
| Port Pixhawk | `/dev/serial/by-id/usb-ArduPilot_Pixhawk1_230021000D51383236333932-if00` | |
| Kamera | `/dev/v4l/by-id/...` (lihat langkah 3) | |
| Jaringan | lihat peringatan di bawah | |

> **Peringatan dokumen berbeda.** `HANDOFF-CLAUDE.md` menyebut hotspot AUV-Link (laptop `10.42.77.1`, Jetson `10.42.77.2`). `Cara-Akses-Jetson-SSH.md` (3 Des) menyatakan hotspot AUV-Link **sudah digantikan** oleh MiFi `roverhyd` (Jetson `192.168.100.148`, DHCP). Pakai jalur yang benar-benar aktif malam ini; Ethernet cadangan `192.168.2.2` selalu bisa dicoba. Catatan repo: Bar30/`SCALED_PRESSURE2` **belum pernah terlihat** pada capture sebelumnya (plan/45, 54), jadi langkah 4 bisa saja gagal; itu hasil yang sah.

## 1. Sambungkan Jetson

Mengaktifkan hotspot di laptop memutus internet/chat. Jalankan di terminal laptop:

```bash
# A. Jalur roverhyd (MiFi) – jalur aktif menurut panduan 3 Des
nmcli -t -f active,ssid dev wifi | grep '^yes'
ssh -o ConnectTimeout=10 auv-wifi 'hostname; ls -ld /home/aero/AUV'

# B. Jalur AUV-Link (hotspot laptop), bila dipakai
ssh -o ConnectTimeout=10 aero@10.42.77.2 'hostname'

# C. Cadangan: Ethernet laptop–Jetson
ssh -o ConnectTimeout=10 aero@192.168.2.2 'hostname; ip -4 addr show wlP1p1s0'

# Setelah masuk
ssh auv-wifi
cd /home/aero/AUV && git log -1 --oneline
```
Lulus: muncul `hostname` dan folder `/home/aero/AUV`. Jika IP berubah, edit `HostName` di `~/.ssh/config`.

## 2. Perangkat dan status (di Jetson)

```bash
cd /home/aero/AUV
bash tools/auv.sh devices
bash tools/auv.sh status
```
Lulus: ada `/dev/serial/by-id/usb-ArduPilot_...` dan `/dev/v4l/by-id/...`. Catat nama persisnya di bagian 0.

## 3. Telemetry pasif dan kamera

```bash
PIX=/dev/serial/by-id/usb-ArduPilot_Pixhawk1_230021000D51383236333932-if00   # sesuaikan
bash tools/auv.sh telemetry "$PIX" --seconds 10 | tee /tmp/telemetry-$(date +%H%M).json
CAM=$(ls /dev/v4l/by-id/*index0 | head -1); echo "$CAM"
bash tools/auv.sh camera-check "$CAM"
```
Lulus telemetry: `"ok": true`, heartbeat < 3 s, `ATTITUDE` ada. Lulus kamera: perintah selesai tanpa error (60 frame).
Jangan buka port Pixhawk dari aplikasi lain (QGroundControl/MAVProxy) saat ini berjalan.

## 4. Verifikasi SCALED_PRESSURE2 (Bar30)

```bash
bash tools/auv.sh telemetry "$PIX" --seconds 15 | python3 -c "
import json,sys;d=json.load(sys.stdin);print(d['messages'].get('SCALED_PRESSURE2','TIDAK ADA'));print(d['latest'].get('SCALED_PRESSURE2'))"
```
Lulus: jumlah > 0 dan `press_abs` ≈ 1000–1030 hPa di udara (tekanan atmosfer), suhu masuk akal. Gagal: `TIDAK ADA` → Bar30 belum terdeteksi (cek kabel I2C, `BARO2_*`/`EK3`, firmware) **dan mode video tidak boleh dijalankan**. Jangan mengubah parameter malam ini; catat saja.
Tes selam kasar (opsional, ember): tenggelamkan sensor ±30 cm, `press_abs` naik ≈ 30 hPa lalu turun kembali.

## 5. Arah heading IMU

Pasang Pixhawk pada posisi kendaraan (depan = hidung). Jalankan pasif dan putar kendaraan **searah jarum jam dilihat dari atas** sekitar 90°:

```bash
python3 - <<'E'
import time
from pymavlink import mavutil
l=mavutil.mavlink_connection('/dev/serial/by-id/usb-ArduPilot_Pixhawk1_230021000D51383236333932-if00',baud=115200,autoreconnect=False)
t=time.time()
while time.time()-t<20:
    m=l.recv_match(type='ATTITUDE',blocking=True,timeout=1)
    if m:print('yaw_deg=%.1f'%(m.yaw*57.2958),'gyro_z_rad_s=%.2f'%m.yawspeed)
E
```
Lulus: putar CW → `yaw_deg` **naik** (ArduPilot NED: CW = positif). Estimator memakai FLU di mana CW = **negatif**; adapter sudah membalik tanda (`frame_flip=(1,-1,-1)`). Bila yang terbaca berlawanan, **jangan ubah kode di lapangan**; catat dan lapor. Jauhkan dari logam/magnet; heading magnetometer berbelok bila ada besi di dekatnya.

## 6. Adapter sensor, pasif

```bash
.venv-vehicle/bin/python tools/request_rates.py "$PIX"            # wajib setiap setelah Pixhawk reboot
.venv-vehicle/bin/python tools/sensor_adapter_passive.py "$PIX" --seconds 20
```
Tanpa `request_rates.py`, stream default ArduSub sekitar 2 Hz lebih tua dari batas adapter 0,25 s → `stale_imu` (terbukti 8 Desember). `request_rates.py` hanya meminta laju pesan (RAW_IMU 20 Hz, SCALED_PRESSURE2 10 Hz), hilang saat reboot, tidak menyentuh parameter/motor. Di laptop ganti `.venv-vehicle/bin/python` dengan `ros2_ws/.venv-ros310/bin/python`.
Lulus: `"estimator_ok"` > 0, `not_ready` kosong atau hanya di detik awal, `last.depth_m` ≈ 0 di udara (±0,3 m), `last.yaw_rad` berubah bila kendaraan diputar. `missing_pressure` = langkah 4 gagal. Skrip ini hanya menerima; tidak mengirim apa pun. DVL tidak diperlukan.

## 7. Uji thruster di meja — TERKUNCI

**Jangan jalankan bagian ini sebelum pengguna mengizinkan secara eksplisit.** Kode `thruster_output.py` saat ini tidak mengirim ke Pixhawk; pengirim uji meja: `tools/thruster_bench.py` (default simulasi; kirim hanya dengan `--send` + mengetik `jalankan`; PWM ≤ 1550 µs, ≤ 2 s, satu kanal sekali lewat MAV_CMD_DO_MOTOR_TEST). Prosedur yang akan dipakai:

1. **Baling-baling dilepas** (ketujuh thruster), kendaraan di meja, tidak di air, lepas kabel yang tidak perlu.
2. Catu daya dengan sekring/saklar kill fisik terjangkau tangan; satu orang memegang kill.
3. Cek kill switch **sebelum** apa pun: kill ditekan → keluaran semua nol; kill dilepas tidak boleh menghidupkan motor sendiri (latching, perlu reset eksplisit).
4. Tes kering lebih dulu di laptop: `python3 -m unittest discover -s autonomy/tests -q` (semua pengaman: basi, disarm, kill, estimator tidak valid → nol).
5. Baru setelah izin: baca arah putar tiap kanal pada output PWM kecil (≤ 1550 µs, ≤ 2 detik per kanal), satu kanal sekali, catat arah dan `reverse`/`trim` yang dibutuhkan.
6. Akhiri: disarm, lepas daya, periksa tidak ada kanal yang tetap bergerak.
Hentikan seketika bila ada putaran tak terduga, panas, atau bau.

## Catatan hasil

| Langkah | Lulus/Gagal | Catatan |
|---|---|---|
| 1 Jetson | | |
| 2 Perangkat | | |
| 3 Telemetry / kamera | | |
| 4 SCALED_PRESSURE2 | Gagal (8 Des, laptop USB) | 0 pesan. `BARO_PROBE_EXT=768`, `BARO_EXT_BUS=1` benar; `BARO2_DEVID=0` → tidak terdeteksi saat boot. Cek kabel I2C/daya lalu reboot. Bukti `evidence/pixhawk-passive-20261208/` |
| 5 Arah heading | Sebagian (8 Des, laptop USB) | Putar CW → yaw NED naik +69,7° (lulus tanda yaw). Saat diam 25 s: gyro integral 0,0° tetapi yaw NED bergeser −32,4° (≈ −1°/s) → EKF menarik heading ke magnetometer; kalibrasi kompas/interferensi logam belum diperiksa. Tanda gyro FLU setelah adapter belum terbukti terukur (perlu rotasi ulang). Bukti `evidence/pixhawk-passive-20261208/heading-*.txt`. Setelah kalibrasi kompas (oleh tim): diam 15 s → yaw −0,6°, gyro −0,3° (drift beres). Rotasi tak sengaja di detik 16–20: yaw NED +75°, integral gyro FLU −43° → tanda benar, besar belum cocok (perlu rekaman putaran terkontrol). Bukti: evidence/pixhawk-passive-20261208/heading-rest-after-cal.txt. |
| 6 Adapter pasif | Gagal (8 Des) | Setelah `request_rates.py`: hanya `missing_pressure` (langkah 4). IMU segar 20 Hz |
| 7 Thruster meja (hanya bila diizinkan) | PWM lulus (9 Des, via Jetson) | Arm via MAVLink diterima, konfigurasi Pixhawk tidak diubah. Ketujuh output 1–7 mengeluarkan 1530 µs bergiliran (motor N = output N; ArduSub BOARD order 0-based, wajib arm ulang + jeda 10 s per motor). Arah putar fisik dicatat pengamat. Bukti `evidence/pixhawk-passive-20261208/thruster-bench-*.txt` |
