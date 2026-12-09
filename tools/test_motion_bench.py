import subprocess
import sys
import unittest
import motion_bench as m


class T(unittest.TestCase):
    def test_control(self):
        self.assertEqual(m.control('maju', 150), (150, 0, 500, 0))
        self.assertEqual(m.control('naik', 300), (0, 0, 650, 0))
        self.assertEqual(m.control('naik', -300), (0, 0, 350, 0))
        self.assertEqual(m.control('putar', -100), (0, -100, 500, 0))  # mixer CUSTOM_7T: putar lewat y
        self.assertEqual(m.control('samping', 500), (0, 0, 500, 500))  # sway kanan lewat r

    def test_limits(self):
        for a in (('maju', 501, 1), ('maju', 0, 1), ('maju', 100, 10.1), ('terbang', 100, 1)):
            with self.assertRaises(ValueError): m.check(*a)

    def test_dry_run_sends_nothing(self):
        r = subprocess.run([sys.executable, m.__file__, '/dev/null', '--axis', 'naik'], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('SIMULASI', r.stdout)


if __name__ == '__main__': unittest.main()
