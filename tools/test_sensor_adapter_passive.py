import unittest
from types import SimpleNamespace as NS
import sensor_adapter_passive as s


class Link:
    def __init__(self, with_p2): self.i = 0; self.p2 = with_p2; self.t = 0.
    def recv_match(self, blocking=True, timeout=0):
        self.i += 1
        if self.i % 2: return NS(get_type=lambda: 'RAW_IMU', xgyro=0, ygyro=0, zgyro=0, xacc=0, yacc=0, zacc=-1000, xmag=200, ymag=0, zmag=450)
        return NS(get_type=lambda: 'SCALED_PRESSURE2' if self.p2 else 'SCALED_PRESSURE', press_abs=1073.)


class T(unittest.TestCase):
    def run_link(self, p2):
        t = [0.]
        def clock(): t[0] += .02; return t[0]
        return s.run(Link(p2), 1, clock)
    def test_ok(self): self.assertGreater(self.run_link(True)['estimator_ok'], 20)
    def test_no_pressure2(self):
        r = self.run_link(False); self.assertEqual(r['estimator_ok'], 0); self.assertIn('missing_pressure', r['not_ready'])
    def test_no_transmit(self):
        src = open(s.__file__).read()
        for w in ('.send', 'heartbeat_send', 'command_long', 'param_set'): self.assertNotIn(w, src)

if __name__ == '__main__': unittest.main()
