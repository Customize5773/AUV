import subprocess
import sys
import unittest
import thruster_bench as b


class T(unittest.TestCase):
    def test_limits(self):
        self.assertEqual(b.plan([1, 7], 50, 2), [(1, 1550, 2), (7, 1550, 2)])
        for args in (([1], 51, 1), ([1], 0, 1), ([1], 30, 2.1), ([0], 30, 1), ([8], 30, 1), ([], 30, 1)):
            with self.assertRaises(ValueError): b.plan(*args)

    def test_dry_run_sends_nothing(self):
        # perangkat palsu: simulasi tidak boleh membuka port atau bertanya
        r = subprocess.run([sys.executable, b.__file__, '/dev/null'], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('SIMULASI', r.stdout)


if __name__ == '__main__': unittest.main()
