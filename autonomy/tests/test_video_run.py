import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import video_run as v  # noqa: E402


class T(unittest.TestCase):
    def test_parse_default(self):
        self.assertEqual(v.parse(v.DEFAULT), [('naik', -300, 3.), ('maju', 300, 8.), ('putar', 300, 6.), ('maju', 300, 8.)])

    def test_limits(self):
        for bad in ('maju:501:1', 'maju:100:0', 'maju:100:31', 'terbang:1:1', 'maju:100:30,maju:100:30,maju:100:30,maju:100:30,maju:100:1'):
            with self.assertRaises(ValueError): v.parse(bad)

    def test_command_keeps_down_bias(self):
        self.assertEqual(v.command('maju', 300, -100), (300, 0, 450, 0))   # maju + dorong turun tetap
        self.assertEqual(v.command('putar', 300, -100), (0, 300, 450, 0))  # putar CW lewat y (kalibrasi mixer)
        self.assertEqual(v.command('naik', -300, -100), (0, 0, 350, 0))    # langkah naik mengganti bias
        self.assertEqual(v.command('diam', 0, -100), (0, 0, 450, 0))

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
