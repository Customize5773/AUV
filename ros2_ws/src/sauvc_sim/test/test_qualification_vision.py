import math
import unittest
from sauvc_sim.qualification import QualificationVision


class T(unittest.TestCase):
    def test_full_sequence_without_position(self):
        c = QualificationVision(); t = 0.; z = 0.; yaw = 0.
        step = lambda det=None: c.command((0., 0., z, yaw), t, det, 0. if det else 9.)
        step(); self.assertEqual(c.state, 'DIVE')
        z = -.3; t += .1; step(); self.assertEqual(c.state, 'FIND_GATE')
        gate = dict(bearing=.2, distance=4., stamp=t)
        t += .1; step(gate); self.assertEqual(c.state, 'FOLLOW')
        t += .1; vx, _, _, w = step(gate); self.assertGreater(w, 0); self.assertLess(vx, .3)  # gate di kiri -> belok kiri, pelan
        t += .1; step(dict(bearing=0., distance=1.7, stamp=t)); self.assertEqual(c.state, 'PASS_OUT')
        t += (1.7+c.CLEARANCE)/c.PASS_SPEED+.1; step(); self.assertEqual(c.state, 'TURN')
        for _ in range(200):  # putar searah jarum jam = yaw turun
            yaw -= .02; t += .05; _, _, _, w = step()
            if c.state != 'TURN': break
            self.assertLess(w, 0)
        self.assertEqual(c.state, 'FIND_RETURN'); self.assertAlmostEqual(yaw, -math.pi, delta=.05)
        t += .1; step(dict(bearing=0., distance=3., stamp=t)); self.assertEqual(c.state, 'FOLLOW_RETURN')
        t += .1; step()
        t += 1.2; step(); self.assertEqual(c.state, 'FIND_RETURN')  # hilang jauh (3 m) -> cari lagi, bukan lewat
        t += .1; step(dict(bearing=0., distance=2., stamp=t)); t += .1; step(); t += 1.2; step()
        self.assertEqual(c.state, 'PASS_BACK')  # hilang dekat (zona buta) -> lewat
        t += 20; step(); self.assertEqual(c.state, 'SURFACE')
        z = -.05; t += .1; step(); self.assertEqual(c.state, 'STOP'); t += 1.1; step(); self.assertEqual(c.state, 'DONE')

    def test_gate_not_found_aborts(self):
        c = QualificationVision(); c.command((0, 0, -.3, 0), 0., None, 9.); c.command((0, 0, -.3, 0), .1, None, 9.)
        self.assertEqual(c.command((0, 0, -.3, 0), 30., None, 9.), (0., 0., 0., 0.)); self.assertEqual(c.reason, 'gate_not_found')


if __name__ == '__main__': unittest.main()


def test_find_return_backs_off_then_only_sweeps():
    c = QualificationVision(); c.state, c.since, c.started = 'FIND_RETURN', 10., 0.
    assert c.command((0, 0, -.5, 0), 11., None, 9.)[0] < 0  # gate terlalu dekat setelah putar: mundur
    assert c.command((0, 0, -.5, 0), 10.+c.BACK_S+1, None, 9.)[0] == 0  # batas mundur
    c.state = 'FIND_GATE'
    assert c.command((0, 0, -.5, 0), 11., None, 9.)[0] == 0  # pencarian awal tidak mundur
