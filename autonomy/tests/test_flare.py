"""FlareBumper loop tertutup: kinematika sederhana + kamera pinhole (HFOV 80°, 1920 px), tanpa peta XY."""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from auv_autonomy.control import Detection, FlareBumper  # noqa: E402

W, F = 1920., 1920 / (2 * math.tan(math.radians(40)))
V, YAW_RATE, DT = 2., 60., .05  # m/s dan deg/s pada stick penuh (kasar; kalibrasi kolam)


def camera(pose, flares, max_range=6., min_range=.3):
    x, y, h = pose
    out = []
    for label, (fx, fy) in flares.items():
        dx, dy = fx - x, fy - y
        fwd = dx * math.cos(h) + dy * math.sin(h)
        left = -dx * math.sin(h) + dy * math.cos(h)
        if min_range < fwd and math.hypot(dx, dy) < max_range and abs(math.atan2(left, fwd)) < math.radians(40):
            out.append(Detection(label, F * left / fwd, W, .9, min(1080., F * .8 / fwd)))  # kiri = x positif
    return out


def run(flares, order, pose=(0., 0., 0.), seconds=120., **kw):
    bot, p, hits, t = FlareBumper(order, **kw), list(pose), set(), 0.
    while t < seconds and bot.state not in ('DONE', 'ABORT'):
        cmd, _ = bot.step(camera(p, flares), 0., None, t)
        p[2] -= math.radians(cmd.yaw * YAW_RATE) * DT  # yaw + = putar kanan (heading matematis turun)
        p[0] += cmd.forward * V * DT * math.cos(p[2]); p[1] += cmd.forward * V * DT * math.sin(p[2])
        hits |= {k for k, (fx, fy) in flares.items() if math.hypot(fx - p[0], fy - p[1]) < .2}  # setengah lebar hull
        t += DT
    return bot, hits


def test_hits_flares_in_order_left_and_right():
    flares = {'yellow_flare': (4., 1.), 'blue_flare': (7., -1.5), 'red_flare': (10., .5)}
    bot, hits = run(flares, ['yellow_flare', 'blue_flare', 'red_flare'])
    assert bot.state == 'DONE' and hits == set(flares)


def test_flare_behind_is_found_by_search():
    bot, hits = run({'red_flare': (-3., 1.)}, ['red_flare'])
    assert bot.state == 'DONE' and hits == {'red_flare'}


def test_lost_while_far_never_rams():
    bot = FlareBumper(['red_flare'])
    far = [Detection('red_flare', 0., W, .9, 100.)]  # tiang kecil: jauh
    bot.step(far, 0., None, 0.)
    bot.step(far, 0., None, .1)
    bot.step([], 0., None, 1.)
    assert bot.state == 'SEARCH'


def test_lost_while_close_rams_then_backs_off():
    bot = FlareBumper(['red_flare'])
    bot.step([Detection('red_flare', 0., W, .9, 900.)], 0., None, 0.)
    cmd, _ = bot.step([], 0., None, 1.)
    assert bot.state == 'RAM' and cmd.forward > 0
    cmd, _ = bot.step([], 0., None, 4.5)
    assert bot.state == 'BACK' and cmd.forward < 0


def test_stale_detection_is_ignored_and_search_times_out():
    bot = FlareBumper(['red_flare'], search_s=10.)
    cmd, _ = bot.step([Detection('red_flare', 0., W, .9, 900.)], 2., None, 0.)  # basi 2 s
    assert bot.state == 'SEARCH' and cmd.forward == 0
    bot.step([], 0., None, 11.)
    assert bot.state == 'ABORT'
