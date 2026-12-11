import argparse
import glob
import time

from auv_autonomy.pixhawk_link import NEUTRAL, stick

AXES = {'maju': 'forward', 'samping': 'lateral', 'putar': 'yaw', 'naik': 'vertical', 'diam': None}
DEFAULT = 'naik:-300:3,maju:300:8,putar:300:6,maju:300:8'
MAX_LEVEL, MAX_STEP_S, MAX_TOTAL_S = 500, 30., 120.


def parse(text):
    """'gerak:level:detik,...' -> [(gerak, level, detik)]. Nilai di luar batas ditolak."""
    steps = []
    for part in text.split(','):
        name, level, seconds = part.strip().split(':')
        level, seconds = int(level), float(seconds)
        if name not in AXES: raise ValueError(f'gerak {name!r} harus salah satu {list(AXES)}')
        if abs(level) > MAX_LEVEL: raise ValueError(f'level {level} di luar -{MAX_LEVEL}..{MAX_LEVEL}')
        if not 0 < seconds <= MAX_STEP_S: raise ValueError(f'durasi {seconds} di luar 0..{MAX_STEP_S} s')
        steps.append((name, level, seconds))
    if sum(s for *_, s in steps) > MAX_TOTAL_S: raise ValueError(f'total lebih dari {MAX_TOTAL_S} s')
    return steps


def command(name, level, down):
    """(x, y, z, r) MANUAL_CONTROL untuk satu langkah; vertikal = down kecuali langkah 'naik'."""
    want = dict(vertical=down / 1000)
    if AXES[name]:
        want[AXES[name]] = level / 1000
    return stick(**want, limit=MAX_LEVEL)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--steps', default=DEFAULT)
    ap.add_argument('--down', type=int, default=-100, help='dorongan vertikal tetap selama misi, -500..0 (negatif = turun)')
    ap.add_argument('--device', default=(glob.glob('/dev/serial/by-id/*ArduPilot*') or [''])[0])
    ap.add_argument('--send', action='store_true', help='kirim ke Pixhawk (default simulasi)')
    a = ap.parse_args()
    try:
        steps = parse(a.steps)
        if not -MAX_LEVEL <= a.down <= 0: raise ValueError('--down harus -500..0')
    except ValueError as e:
        ap.error(str(e))
    plan = [(n, l, s, command(n, l, a.down)) for n, l, s in steps]
    t = 0.
    for n, l, s, xyzr in plan:
        print(f'{t:5.1f}-{t + s:5.1f} s  {n:7s} {l:+4d}  MANUAL_CONTROL x,y,z,r={xyzr}')
        t += s
    if not a.send:
        print('SIMULASI: tidak ada yang dikirim.')
        return
    if input("Kapal di air, area aman, kill siap? ketik 'jalankan': ").strip() != 'jalankan':
        ap.exit(1, 'dibatalkan\n')
    from auv_autonomy.pixhawk_link import PixhawkLink
    try:
        link = PixhawkLink(a.device)
    except (ValueError, RuntimeError) as e:
        ap.exit(1, f'{e}\n')
    try:
        link.arm()
        start = time.monotonic()
        for n, l, s, xyzr in plan:
            print(f'{time.monotonic() - start:5.1f} s  mulai {n} {l:+d} selama {s} s', flush=True)
            link.hold(xyzr, s)
        print(f'{time.monotonic() - start:5.1f} s  selesai', flush=True)
    except KeyboardInterrupt:
        print('Ctrl-C: berhenti', flush=True)
    finally:
        link.hold(NEUTRAL, .5)
        link.disarm()
        link.close()


if __name__ == '__main__':
    main()
