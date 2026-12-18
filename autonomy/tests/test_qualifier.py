import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from auv_autonomy.control import Detection, Qualifier, turn_step, wrap  # noqa: E402

G = [Detection('gate', 0., 1920)]


def run(q, script, heading=100., dt=.1, turn_rate=20.):
    """script(t, state) -> detections. Heading berputar mengikuti target (laju terbatas) seperti kapal."""
    t, log = 0., []
    while t < 200 and q.state not in ('DONE', 'ABORT'):
        cmd, target = q.step(script(t, q.state), 0., heading, t)
        if target is not None:
            heading = (heading + max(-turn_rate * dt, min(turn_rate * dt, wrap(target - heading)))) % 360
        if not log or log[-1][0] != q.state:
            log.append((q.state, round(t, 1), round(heading)))
        t += dt
    return log, heading


class T(unittest.TestCase):
    def test_full_qualification_pass_uturn_pass(self):
        def script(t, state):  # gate terlihat 5..10 s (pergi) dan lagi 35..40 s (balik)
            return G if 5 <= t < 10 or 35 <= t < 40 else []
        q = Qualifier(pass_s=4.)
        log, heading = run(q, script)
        states = [s for s, *_ in log]
        self.assertEqual(states, ['CRUISE', 'FOLLOW', 'PASS', 'TURN', 'CRUISE', 'FOLLOW', 'PASS', 'DONE'])
        self.assertEqual(q.passes, 2)
        self.assertLessEqual(abs(wrap(heading - 280)), 3)  # pulang = 100 + 180

    def test_uturn_goes_clockwise(self):
        target, done, fin = turn_step(100., 180, 0., 100.)
        self.assertEqual((target, fin), (190., False))   # target pertama +90: ke kanan
        target, done, fin = turn_step(100., 180, done, 185.)
        self.assertEqual((target, done), (280., 90.))    # mendekati +90 -> langsung target +180, tetap ke kanan
        self.assertTrue(turn_step(100., 180, 90., 279.)[2])

    def test_brief_false_gate_does_not_count_as_pass(self):
        q = Qualifier(min_seen_s=1., lost_s=1.)
        log, _ = run(q, lambda t, s: G if 2 <= t < 2.3 else [])  # kedip 0,3 s
        self.assertNotIn('PASS', [s for s, *_ in log])
        self.assertEqual(q.state, 'ABORT')  # tak pernah lewat: timeout lintasan -> netral

    def test_done_and_abort_are_neutral(self):
        q = Qualifier(leg_s=5.)
        cmd, h = q.step([], 0., 100., 0.)
        self.assertGreater(cmd.forward, 0); self.assertIsNone(h)  # lurus = stick saja, ArduSub menahan heading
        cmd, h = q.step([], 0., 100., 6.)
        self.assertEqual((q.state, cmd.forward, h), ('ABORT', 0., None))

    def test_turn_without_compass_aborts(self):
        q = Qualifier(); q.step([], 0., None, 0.); q.change('TURN', 1.)
        self.assertEqual(q.step([], 0., None, 1.5)[0].forward, 0.); self.assertEqual(q.state, 'ABORT')


if __name__ == '__main__':
    unittest.main()
