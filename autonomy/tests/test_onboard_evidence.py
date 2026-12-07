import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # jalan tanpa PYTHONPATH
from auv_autonomy.arena_mission import ArenaController
from auv_autonomy.onboard_evidence import GateCrossing, outside_target_zone


class OnboardEvidence(unittest.TestCase):
    def test_gate_needs_opening_then_full_body_past(self):
        g = GateCrossing((-2.05, -.45))
        gate = (12.7, 8.)
        self.assertFalse(g.update((12.0, 8., -1., 0.), gate))   # belum sampai
        self.assertFalse(g.update((12.7, 8., -1., 0.), gate))   # memotong bukaan, belum lewat penuh
        self.assertTrue(g.update((13.2, 8., -1., 0.), gate))    # seluruh badan lewat

    def test_gate_outside_opening_is_not_a_crossing(self):
        g = GateCrossing((-2.05, -.45))
        gate = (12.7, 8.)
        g.update((12.7, 9.5, -1., 0.), gate)                    # lewat di samping tiang
        self.assertFalse(g.update((13.2, 9.5, -1., 0.), gate))

    def test_target_zone_exit_needs_whole_body_out(self):
        self.assertFalse(outside_target_zone((21.1, 18., -.9, 0.)))
        self.assertTrue(outside_target_zone((20.6, 18., -.9, 0.)))

    def test_controller_ignores_referee_navigation_field(self):
        c = ArenaController(edition='2027'); c.started = 1.; c.state = 'NAVIGATE'; c.since = 1.; c.avoided = True
        c.command((5., 8., -1., 0.), 2., {'navigation_passed': True})
        self.assertEqual(c.state, 'NAVIGATE')

    def test_qualification_done_after_one_second_still_without_referee(self):
        from auv_autonomy.qualification import QualificationController
        c = QualificationController(physical=True); c.started = 0.; c.change('STOP', 10.)
        c.command((9.3, 4., -.05, 3.14), 10.5, None, 0., {})
        self.assertEqual(c.state, 'STOP')
        c.command((9.3, 4., -.05, 3.14), 11., None, 0., {})
        self.assertEqual(c.state, 'DONE')

    def test_dynamic_qualification_ignores_referee_crossing(self):
        from auv_autonomy.qualification import QualificationController
        c = QualificationController(physical=True); c.started = 0.; c.change('FIND_GATE', 0.)
        c.command((5., 4., -.5, 0.), 1., None, 99., {'qualification_passed': True})
        self.assertNotEqual(c.state, 'SURFACE')


if __name__ == '__main__':
    unittest.main()
