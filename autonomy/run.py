"""Loop autonomy kapal: kamera -> deteksi (gate, suar) -> aturan kontrol -> Pixhawk (MANUAL_CONTROL 10 Hz).

Default SIMULASI: kamera dan detektor jalan, perintah hanya dicetak, Pixhawk tidak disentuh.
Kirim sungguhan: --send, ketik 'jalankan', lalu switch pin 31: OFF dulu, ON = ARM dan misi mulai.
Kapal diikat / di kolam dengan kill dipegang.
Selesai saat --seconds habis, switch OFF (atau kabel lepas), atau Ctrl-C: netral lalu disarm.
"""
import argparse
import glob
import time

from auv_autonomy.control import Params, Tracker, decide
from auv_autonomy.pixhawk_link import NEUTRAL, stick


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--camera', default=(glob.glob('/dev/v4l/by-id/*exploreHD*index0') or [''])[0])
    ap.add_argument('--device', default=(glob.glob('/dev/serial/by-id/*ArduPilot*') or [''])[0])
    ap.add_argument('--seconds', type=float, default=60, help='batas waktu misi (maks 600)')
    ap.add_argument('--send', action='store_true', help='kirim ke Pixhawk (default simulasi)')
    ap.add_argument('--view', type=int, metavar='PORT', help='viewer kamera di 127.0.0.1:PORT (buka lewat SSH tunnel)')
    ap.add_argument('--engine', help='folder export model arena (mis. ~/AUV/vision-test/reports/jetson-export-arena-v3); default model gate')
    ap.add_argument('--threshold', type=float, default=.25, help='ambang skor untuk --engine')
    ap.add_argument('--no-verify', action='store_true', help='matikan verifier dua tiang oranye (untuk perbandingan)')
    ap.add_argument('--smooth', type=float, default=.4, help='0..1; kecil = x lebih halus tapi lebih lambat')
    ap.add_argument('--max-jump', type=float, default=150., help='piksel; lompatan target lebih jauh dianggap deteksi palsu')
    for name, value in vars(Params()).items():  # semua parameter kontrol bisa diatur dari command line
        ap.add_argument('--' + name.replace('_', '-'), type=type(value), default=value)
    a = ap.parse_args()
    if not 0 < a.seconds <= 600:
        ap.error('--seconds harus 0..600')
    params = Params(**{k: getattr(a, k) for k in vars(Params())})
    tracker = Tracker(a.max_jump, params.max_age, a.smooth)
    print(params, flush=True)

    from auv_autonomy.perception import YoloDetector
    detector = YoloDetector(a.camera, verify=not a.no_verify, engine=a.engine, threshold=a.threshold)
    viewer = None
    if a.view:
        from auv_autonomy.viewer import Viewer
        viewer = Viewer(a.view)
        print(f'viewer: di laptop jalankan  ssh -L {a.view}:127.0.0.1:{a.view} auv-wifi  lalu buka http://localhost:{a.view}', flush=True)
    link = None
    if a.send:
        if input("Kapal aman & kill dipegang? ketik 'jalankan': ").strip() != 'jalankan':
            ap.exit(1, 'dibatalkan\n')
        from auv_autonomy.pixhawk_link import PixhawkLink
        link = PixhawkLink(a.device)
    try:
        if link:
            from auv_autonomy.arm_switch import read_switch
            print('switch pin 31: tunggu OFF...', flush=True)
            while read_switch():
                time.sleep(.2)
            print('OFF. Nyalakan switch (ON = ARM, misi mulai)', flush=True)
            while not (read_switch() and (time.sleep(.2) or read_switch())):  # ON dua kali berturut
                time.sleep(.2)
            link.arm()
        end, next_check = time.monotonic() + a.seconds, 0.
        while time.monotonic() < end:
            if link and time.monotonic() >= next_check:  # ponytail: gpioget ~5 Hz, cukup untuk kill lunak
                next_check = time.monotonic() + .2
                if not read_switch():
                    print('switch OFF: berhenti', flush=True)
                    break
            raw, stamp = detector.read()
            detections = tracker.update(raw, stamp, detector.candidates) if stamp else []
            cmd = decide(detections, params, age=time.monotonic() - stamp)
            xyzr = stick(cmd.forward, cmd.lateral, cmd.yaw)
            seen = f"{len(raw)} det, ikut " + (' '.join(f'{d.label}@{d.x:+.0f}' for d in detections) or '-')
            if getattr(detector, 'rejected', None):
                seen += ' | tolak: ' + ','.join(sorted(set(detector.rejected)))
            print(f'{seen:24s} -> maju {cmd.forward:+.2f} sway {cmd.lateral:+.2f} yaw {cmd.yaw:+.2f}  stick {xyzr}', flush=True)
            if viewer and stamp:
                viewer.publish(detector.jpeg(detections))
            if link:
                link.send(xyzr)
            else:
                time.sleep(.1)
    except KeyboardInterrupt:
        print('Ctrl-C: berhenti', flush=True)
    finally:
        if link:
            link.hold(NEUTRAL, .5)
            link.disarm()
            link.close()
        if viewer:
            viewer.close()
        detector.close()


if __name__ == '__main__':
    main()
