"""Uji perintah gerak lewat mixer Pixhawk: maju / samping / naik / putar, kapal DIIKAT.

Beda dengan thruster_bench (satu motor langsung): ini mengirim MANUAL_CONTROL seperti joystick,
jadi Pixhawk sendiri yang mencampur ke 7 motor (termasuk koreksi arah motor). Hasil: PWM tiap output.
Default SIMULASI. Kirim hanya dengan --send DAN mengetik 'jalankan'. Mode Pixhawk harus sudah MANUAL;
alat tidak mengubah mode atau parameter. Arm di awal, selalu disarm di akhir (juga Ctrl-C).
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'autonomy'))
from auv_autonomy.pixhawk_link import NEUTRAL, stick  # noqa: E402

AXES = {'maju': 'forward', 'samping': 'lateral', 'naik': 'vertical', 'putar': 'yaw'}
MAX_SECONDS, MAX_STICK, CAREFUL = 10.0, 500, 300  # uji darat; level > CAREFUL minta konfirmasi tambahan


def control(axis, level):
    """(x, y, z, r) MANUAL_CONTROL untuk satu sumbu. level -1000..1000; negatif = mundur/kiri/turun/kiri."""
    return stick(**{AXES[axis]: level / 1000}, limit=MAX_STICK)


def check(axis, level, seconds):
    if axis not in AXES: raise ValueError(f'axis harus salah satu {list(AXES)}')
    if not level or abs(level) > MAX_STICK: raise ValueError(f'level harus -{MAX_STICK}..{MAX_STICK}, bukan 0')
    if not 0 < seconds <= MAX_SECONDS: raise ValueError(f'durasi harus 0..{MAX_SECONDS} s')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('device')
    ap.add_argument('--axis', choices=list(AXES), required=True)
    ap.add_argument('--level', type=int, default=150, help=f'kekuatan stick -{MAX_STICK}..{MAX_STICK} dari 1000, default 150')
    ap.add_argument('--seconds', type=float, default=2.0, help=f'lama, maks {MAX_SECONDS} s')
    ap.add_argument('--send', action='store_true', help='kirim sungguhan (default simulasi)')
    args = ap.parse_args()
    try:
        check(args.axis, args.level, args.seconds)
    except ValueError as e:
        ap.error(str(e))
    xyzr = control(args.axis, args.level)
    print(f'{args.axis} {args.level:+d}: MANUAL_CONTROL x,y,z,r={xyzr} @ 10 Hz selama {args.seconds} s')
    if not args.send:
        print('SIMULASI: tidak ada yang dikirim.')
        return
    if input("Kapal diikat & kill dipegang? ketik 'jalankan': ").strip() != 'jalankan':
        ap.exit(1, 'dibatalkan\n')
    if abs(args.level) > CAREFUL and input(f"Level {args.level} cukup kuat. Ikatan kapal kuat? ketik 'ya': ").strip() != 'ya':
        ap.exit(1, 'dibatalkan\n')
    from auv_autonomy.pixhawk_link import PixhawkLink
    try:
        link = PixhawkLink(args.device)
    except (ValueError, RuntimeError) as e:
        ap.exit(1, f'{e}\n')
    try:
        link.arm()
        seen = []
        link.hold(xyzr, args.seconds, seen.append)
        link.hold(NEUTRAL, 1)
        if seen:
            mid = seen[len(seen) // 2]  # sampel tengah, sudah stabil
            print('PWM output 1..7 saat perintah:', mid)
            print('selisih dari 1500           :', [v - 1500 for v in mid])
        else:
            print('tidak ada SERVO_OUTPUT_RAW (arm ditolak? lihat pesan pixhawk)')
    finally:
        link.disarm()
        link.close()


if __name__ == '__main__':
    main()
