import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import video_run as v  # noqa: E402


class T(unittest.TestCase):
    def test_parse_default(self):
        self.assertEqual(v.parse(v.DEFAULT), [('naik', -300, 3.), ('maju', 300, 8.), ('putar', 180, 15.), ('maju', 300, 8.)])

    def test_limits(self):
        for bad in ('maju:501:1', 'putar:-90:5', 'putar:400:5', 'maju:100:0', 'maju:100:31', 'terbang:1:1', 'maju:100:30,maju:100:30,maju:100:30,maju:100:30,maju:100:1'):
            with self.assertRaises(ValueError): v.parse(bad)

    def test_command_keeps_down_bias(self):
        self.assertEqual(v.command('maju', 300, -100), (300, 0, 450, 0))   # maju + dorong turun tetap
        self.assertEqual(v.command('putar', 300, -100), (0, 300, 450, 0))  # putar CW lewat y (kalibrasi mixer)
        self.assertEqual(v.command('naik', -300, -100), (0, 0, 350, 0))    # langkah naik mengganti bias
        self.assertEqual(v.command('diam', 0, -100), (0, 0, 450, 0))
        self.assertEqual(v.command('putarw', 300, 0), (0, 300, 500, 0))  # cadangan waktu: stick yaw lewat y

    def test_turn_is_clockwise_through_90_degree_targets(self):
        class Fake:
            yaw, targets = 350., []
            def steer(self, xyzr, h): self.targets.append(h); self.yaw = (self.yaw + max(-10, min(10, v.wrap(h - self.yaw)))) % 360
            def get_heading(self): return self.yaw
        f, t = Fake(), [0.]
        self.assertTrue(v.turn(f, 350., 180, 30, now=lambda: t[0], sleep=lambda d: t.__setitem__(0, t[0] + d)))
        self.assertEqual(sorted(set(round(h) for h in f.targets)), [80, 170])  # 350+90, 350+180: lewat kanan
        self.assertLessEqual(abs(v.wrap(170 - f.yaw)), v.HEADING_DEADBAND)
        f.yaw = 0.; t[0] = 0.
        self.assertFalse(v.turn(Fake(), 0., 180, .2, now=lambda: t[0], sleep=lambda d: t.__setitem__(0, t[0] + 1)))

    def test_wait_switch_debounce(self):
        seq = iter([1, 0, 1] + [0] * 100); n = []
        v.wait_switch(lambda: next(seq), idle=lambda: n.append(1), debounce=0)
        self.assertEqual(len(n), 4)  # pantulan 0 lalu 1 diabaikan sampai 0 stabil

    def test_no_prompt_needs_switch(self):
        r = subprocess.run([sys.executable, str(ROOT / 'video_run.py'), '--send', '--no-prompt'], capture_output=True, text=True, stdin=subprocess.DEVNULL, cwd=ROOT)
        self.assertNotEqual(r.returncode, 0); self.assertIn('--wait-switch', r.stderr)

    def test_down_bias_refused_in_alt_hold(self):
        r = subprocess.run([sys.executable, str(ROOT / 'video_run.py'), '--down', '-100'], capture_output=True, text=True, stdin=subprocess.DEVNULL, cwd=ROOT)
        self.assertNotEqual(r.returncode, 0); self.assertIn('ALT_HOLD', r.stderr)

    def test_dry_run_sends_nothing(self):
        r = subprocess.run([sys.executable, str(ROOT / 'video_run.py')], capture_output=True, text=True, stdin=subprocess.DEVNULL, cwd=ROOT)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertIn('SIMULASI', r.stdout)


if __name__ == '__main__': unittest.main()


def test_switch_guard_trips_after_consecutive_off():
    import pytest
    from video_run import SwitchOff, switch_guard
    reads = iter([1, 0, 1, 1, 1])
    check = switch_guard(lambda: next(reads))
    check(); check(); check(); check()      # 1, 0 (reset), 1, 1 -> belum 3 berturut
    with pytest.raises(SwitchOff):
        check()                              # 1 ketiga berturut
    switch_guard(None)()                     # tanpa --wait-switch: tidak pernah trip
