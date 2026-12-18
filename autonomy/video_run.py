import argparse
import glob
import time

from auv_autonomy.pixhawk_link import HEADING_DEADBAND, NEUTRAL, stick, wrap

AXES = {'maju': 'forward', 'samping': 'lateral', 'putar': 'yaw', 'putarw': 'yaw', 'naik': 'vertical', 'diam': None}  # putarw = putar stick berbasis waktu (cadangan tanpa kompas)
DEFAULT = 'naik:-300:3,maju:300:8,putar:180:15,maju:300:8'  # putar:<derajat searah jarum jam>:<batas detik>
MAX_LEVEL, MAX_STEP_S, MAX_TOTAL_S = 500, 30., 120.
SWITCH_PIN, DEBOUNCE_S = 31, .2  # header 40-pin (BOARD): pin 31 -> GND saat ditekan, pull-up 10k ke 3.3V


def wait_switch(read, idle=lambda: time.sleep(.05), debounce=DEBOUNCE_S):
    """Tunggu read() == 0 (ditekan) stabil selama debounce detik."""
    since = None
    while True:
        if read():
            since = None
        elif since is None:
            since = time.monotonic()
        elif time.monotonic() - since >= debounce:
            return
        idle()


def gpio_reader(pin=SWITCH_PIN):
    import Jetson.GPIO as GPIO
    GPIO.setwarnings(False); GPIO.setmode(GPIO.BOARD); GPIO.setup(pin, GPIO.IN)
    return lambda: GPIO.input(pin)


def turn(link, start, degrees, timeout, now=time.monotonic, sleep=time.sleep):
    """Putar searah jarum jam `degrees` dari heading `start` lewat target per 90° (jalur terpendek selalu ke kanan).
    True bila sampai (dalam deadband), False bila timeout."""
    end, done = now() + timeout, 0.
    while now() < end:
        target = (start + min(degrees, done + 90)) % 360
        link.steer(NEUTRAL, target)
        err = abs(wrap(target - link.get_heading()))
        if done + 90 < degrees and err < 20:
            done += 90          # lanjut ke target berikutnya sebelum berhenti: tetap berputar ke kanan
        elif done + 90 >= degrees and err <= HEADING_DEADBAND:
            return True
        sleep(.05)
    return False


def steer_for(link, xyzr, heading, seconds, now=time.monotonic, sleep=time.sleep):
    end = now() + seconds
    while now() < end:
        link.steer(xyzr, heading); sleep(.05)


def parse(text):
    """'gerak:level:detik,...' -> [(gerak, level, detik)]. Nilai di luar batas ditolak."""
    steps = []
    for part in text.split(','):
        name, level, seconds = part.strip().split(':')
        level, seconds = int(level), float(seconds)
        if name not in AXES: raise ValueError(f'gerak {name!r} harus salah satu {list(AXES)}')
        if abs(level) > MAX_LEVEL: raise ValueError(f'level {level} di luar -{MAX_LEVEL}..{MAX_LEVEL}')
        if name == 'putar' and not 0 < level <= 360: raise ValueError(f'putar {level}: derajat searah jarum jam 1..360')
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
    ap.add_argument('--down', type=int, default=0, help='harus 0: PixhawkLink memakai ALT_HOLD (stik z = laju naik/turun, bukan dorongan)')
    ap.add_argument('--depth-target', type=float, default=None,
                help='target kedalaman dalam meter (positif ke bawah)')
    ap.add_argument('--device', default='udpin:127.0.0.1:14551')
    ap.add_argument('--send', action='store_true', help='kirim ke Pixhawk (default simulasi)')
    ap.add_argument('--no-prompt', action='store_true', help='tanpa ketik jalankan (untuk service); wajib dengan --wait-switch')
    ap.add_argument('--wait-switch', action='store_true', help=f'tunggu switch start di pin {SWITCH_PIN} sebelum arm')
    a = ap.parse_args()
    try:
        steps = parse(a.steps)
        # ALT_HOLD: z<500 = turun terus. --down -100 selama 40 s = kapal ke dasar. Pakai naik:-300:3 / --depth-target.
        if a.down != 0: raise ValueError('--down harus 0 di ALT_HOLD (bias tetap = turun terus sampai dasar)')
        if a.depth_target is not None:
            if a.depth_target < 0:
                raise ValueError('--depth-target harus >= 0')
            if a.down != 0:
                raise ValueError('--down harus 0 jika menggunakan --depth-target')
            if any(n == 'naik' for n, _, _ in steps):
                raise ValueError("Langkah 'naik' tidak boleh digunakan bersama --depth-target")
    except ValueError as e:
        ap.error(str(e))

    vertical_down = 0 if a.depth_target is not None else a.down
    plan = [(n, l, s, command(n, l, vertical_down)) for n, l, s in steps]

    t = 0.
    for n, l, s, xyzr in plan:
        print(f'{t:5.1f}-{t + s:5.1f} s  {n:7s} {l:+4d}  ' + (f'heading +{l}° searah jarum jam (maks {s:g} s)' if n == 'putar' else f'MANUAL_CONTROL x,y,z,r={xyzr}' + ('' if n == 'putarw' else ' + tahan heading')))
        t += s
    if a.no_prompt and not (a.wait_switch and a.send):
        ap.error('--no-prompt hanya boleh bersama --wait-switch --send')
    read = gpio_reader() if a.wait_switch else None
    if read and read() == 0:
        ap.exit(1, f'switch pin {SWITCH_PIN} sudah tertekan/terhubung GND sebelum mulai: cek kabel\n')
    if not a.send:
        if read:
            print(f'SIMULASI: tekan switch pin {SWITCH_PIN}...', flush=True); wait_switch(read); print('switch terbaca.')
        print('SIMULASI: tidak ada yang dikirim.')
        return
    if not a.no_prompt and input("Kapal di air, area aman, kill siap? ketik 'jalankan': ").strip() != 'jalankan':
        ap.exit(1, 'dibatalkan\n')
    from auv_autonomy.pixhawk_link import PixhawkLink
    try:
        link = PixhawkLink(a.device)
    except (ValueError, RuntimeError) as e:
        ap.exit(1, f'{e}\n')
    try:
        if read:
            print(f'Menunggu switch pin {SWITCH_PIN} (Ctrl-C batal)...', flush=True)
            wait_switch(read, idle=lambda: link.hold(NEUTRAL, .1))
        link.arm()

        if a.depth_target is not None:
            link.set_depth_target(a.depth_target)

        start = time.monotonic()
        heading = link.get_heading()  # arah lintasan pergi; pulang = +180 setelah putar
        print(f'heading awal {heading:.1f}°', flush=True)
        for n, l, s, xyzr in plan:
            print(f'{time.monotonic() - start:5.1f} s  mulai {n} {l:+d} ({"derajat, batas" if n == "putar" else "selama"} {s} s)', flush=True)
            if n == 'putar':
                ok = turn(link, heading, l, s)
                heading = (heading + l) % 360
                print(f'  putar {"selesai" if ok else "TIMEOUT"}: target {heading:.1f}°, terbaca {link.get_heading():.1f}°', flush=True)
            elif n == 'putarw':
                link.hold(xyzr, s)                      # cadangan: stick yaw berbasis waktu, tanpa kompas
                heading = link.get_heading()            # lintasan pulang lurus di heading setelah putar
            else:
                steer_for(link, xyzr, heading, s)
        print(f'{time.monotonic() - start:5.1f} s  selesai', flush=True)
    except KeyboardInterrupt:
        print('Ctrl-C: berhenti', flush=True)
    finally:
        link.hold(NEUTRAL, .5)
        link.disarm()
        link.close()


if __name__ == '__main__':
    main()
