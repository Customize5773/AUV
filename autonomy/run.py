"""Loop autonomy kapal: kamera -> deteksi (gate, suar) -> aturan kontrol -> Pixhawk (MANUAL_CONTROL 10 Hz).

Default SIMULASI: kamera dan detektor jalan, perintah hanya dicetak, Pixhawk tidak disentuh.
Kirim sungguhan: --send lalu ketik 'jalankan'. Kapal diikat / di kolam dengan kill dipegang.
Selesai saat --seconds habis atau Ctrl-C: netral lalu disarm.
"""
import argparse
import glob
import time

from auv_autonomy.control import Params, decide
from auv_autonomy.pixhawk_link import NEUTRAL, stick


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--camera', default=(glob.glob('/dev/v4l/by-id/*exploreHD*index0') or [''])[0])
    ap.add_argument('--device', default=(glob.glob('/dev/serial/by-id/*ArduPilot*') or [''])[0])
    ap.add_argument('--seconds', type=float, default=60, help='batas waktu misi (maks 600)')
    ap.add_argument('--send', action='store_true', help='kirim ke Pixhawk (default simulasi)')
    for name, value in vars(Params()).items():  # semua parameter kontrol bisa diatur dari command line
        ap.add_argument('--' + name.replace('_', '-'), type=type(value), default=value)
    a = ap.parse_args()
    if not 0 < a.seconds <= 600:
        ap.error('--seconds harus 0..600')
    params = Params(**{k: getattr(a, k) for k in vars(Params())})
    print(params, flush=True)

    from auv_autonomy.perception import YoloDetector
    detector = YoloDetector(a.camera)
    link = None
    if a.send:
        if input("Kapal aman & kill dipegang? ketik 'jalankan': ").strip() != 'jalankan':
            ap.exit(1, 'dibatalkan\n')
        from auv_autonomy.pixhawk_link import PixhawkLink
        link = PixhawkLink(a.device)
    try:
        if link:
            link.arm()
        end = time.monotonic() + a.seconds
        while time.monotonic() < end:
            detections, stamp = detector.read()
            cmd = decide(detections, params, age=time.monotonic() - stamp)
            xyzr = stick(cmd.forward, cmd.lateral, cmd.yaw)
            seen = ' '.join(f'{d.label}@{d.x:+.0f}' for d in detections) or '-'
            print(f'{seen:24s} -> maju {cmd.forward:+.2f} sway {cmd.lateral:+.2f} yaw {cmd.yaw:+.2f}  stick {xyzr}', flush=True)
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
        detector.close()


if __name__ == '__main__':
    main()
