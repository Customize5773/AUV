# Persiapan uji kolam

## Laptop
```bash
cd ~/AUV && git push origin main
ssh auv-wifi            # cadangan: ssh aero@192.168.2.2
```

## Jetson
```bash
cd ~/AUV && git pull && git log -1 --oneline
PX=$(ls /dev/serial/by-id/*)
VJ=~/AUV/vision-test/.venv-jetson/bin/python
```

## Cek (motor diam)
```bash
pgrep -af mavproxy
systemctl is-active auv-video.service      # harus inactive; kalau aktif: sudo systemctl stop auv-video
ls /dev/v4l/by-id/ | grep index0
cd ~/AUV/autonomy
python3 auv_autonomy/arm_switch.py         # Ctrl-C setelah cek
python3 heartbeat_test.py
```

## Video SAUVC
```bash
cd ~/AUV/autonomy
M=naik:-300:3,maju:500:13,putar:180:20,maju:500:4,naik:300:4
$VV video_run.py --steps $M
$VV video_run.py --steps diam:0:60 --send
$VV video_run.py --steps putar:180:20 --send
$VV video_run.py --steps $M --wait-switch --send
```

## Kualifikasi gate
```bash
cd ~/AUV/autonomy
GATE="--engine ~/AUV/vision-test/reports/jetson-export-gate-mix-320-fp16-v2 --threshold 0.5"
DEV="--device udpin:127.0.0.1:14551"
$VJ run.py --seconds 20 $GATE --view 8090
$VJ run.py --qual --depth 0.5 --view 8090 --send $DEV $GATE
```

## Laptop: lihat kamera & ambil log
```bash
ssh -L 8090:127.0.0.1:8090 auv-wifi        # buka http://localhost:8090
scp auv-wifi:AUV/logs/run-*.mp4 auv-wifi:AUV/logs/*.tlog ~/AUV/logs/
```

## ALT_HOLD combined (switch pin 31)
```bash
cd ~/AUV/autonomy
~/AUV/.venv-vehicle/bin/python alt_hold_combined_gpio.py
```

## Take video kapal (kamera DWE, H.264 1080p30)
```bash
mkdir -p ~/AUV/logs/video
CAM=/dev/v4l/by-id/usb-Sonix_Technology_Co.__Ltd._exploreHD_USB_Camera_SN00009-video-index2

# START rekam (latar belakang, tetap jalan walau SSH putus)
nohup gst-launch-1.0 -e v4l2src device=$CAM ! video/x-h264,width=1920,height=1080,framerate=30/1 ! h264parse ! matroskamux ! filesink location=$HOME/AUV/logs/video/dwe-$(date +%Y%m%d-%H%M%S).mkv >/dev/null 2>&1 &
pgrep -af gst-launch                            # cek masih merekam

# misi
cd ~/AUV/autonomy
$VV video_run.py --steps $M --wait-switch --send

# STOP rekam
pkill -INT -f "gst-launch-1.0 -e v4l2src"
ls -lh ~/AUV/logs/video/
```

## Laptop: ambil video
```bash
scp 'auv-wifi:AUV/logs/video/dwe-*.mkv' ~/AUV/logs/



GATE="--engine $HOME/AUV/vision-test/reports/jetson-export-gate-mix-320-fp16-v2 --threshold 0.5"


$VJ run.py --seconds 20 $GATE --view 8090

#####
cd ~/AUV/autonomy && VJ=~/AUV/vision-test/.venv-jetson/bin/python && DEV="--device udpin:127.0.0.1:14551" && GATE="--engine ~/AUV/vision-test/reports/jetson-export-gate-mix-320-fp16-v2 --threshold 0.5"



$VJ run.py --send $DEV $GATE --speed 0 --shift 0 --gate-gain 0 --seconds 60 --view 8090