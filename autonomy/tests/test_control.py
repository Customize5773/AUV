import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # jalan tanpa PYTHONPATH
from auv_autonomy.control import Command, Detection, Params, decide  # noqa: E402
from auv_autonomy.perception import to_detections  # noqa: E402
from auv_autonomy.pixhawk_link import stick  # noqa: E402

W = 1920
gate = lambda x: Detection('gate', x, W)
suar = lambda x: Detection('suar', x, W)


class T(unittest.TestCase):
    def test_gate_steers_toward_gate(self):
        c = decide([gate(480)])
        self.assertGreater(c.forward, 0); self.assertAlmostEqual(c.yaw, .15); self.assertEqual(c.lateral, 0)
        self.assertLess(decide([gate(-480)]).yaw, 0)
        self.assertAlmostEqual(decide([gate(5000)]).yaw, .3)  # dibatasi gate_gain

    def test_gate_gone_means_stop(self):
        self.assertEqual(decide([]), Command())

    def test_suar_outside_band_forward(self):
        for x in (20, -20):
            c = decide([suar(x)])
            self.assertGreater(c.forward, 0); self.assertEqual(c.lateral, 0)

    def test_suar_inside_band_sways_away(self):
        c = decide([suar(10)]); self.assertEqual(c.forward, 0); self.assertLess(c.lateral, 0)
        c = decide([suar(-10)]); self.assertEqual(c.forward, 0); self.assertGreater(c.lateral, 0)
        self.assertGreater(decide([suar(10)], Params(sway_dir=1)).lateral, 0)

    def test_gate_and_suar_together(self):
        c = decide([gate(480), suar(5)])
        self.assertEqual(c.forward, 0); self.assertLess(c.lateral, 0); self.assertGreater(c.yaw, 0)
        c = decide([gate(480), suar(100)])
        self.assertGreater(c.forward, 0); self.assertEqual(c.lateral, 0); self.assertGreater(c.yaw, 0)

    def test_stale_means_stop(self):
        self.assertEqual(decide([gate(0)], age=.6), Command())

    def test_tracker_follows_same_gate(self):
        from auv_autonomy.control import Tracker
        t, g = Tracker(), lambda x, s=.5: Detection('gate', x, W, s)
        self.assertEqual([d.x for d in t.update([g(20, .9), g(440, .5)], 0)], [20])      # awal: skor tertinggi
        self.assertEqual([d.x for d in t.update([g(440, .99), g(-80, .9), g(30)], .1)], [30])  # terdekat, bukan skor
        self.assertEqual(t.update([g(440, .99)], .2), [])                                 # lompatan jauh ditolak
        self.assertEqual([d.x for d in t.update([g(440, .99)], .9)], [440])              # hilang > 0,5 s: target baru

    def test_box_to_x(self):
        d, = to_detections([dict(bbox=[1000, 0, 1200, 100], score=.9)])
        self.assertEqual((d.label, d.x), ('gate', 140))

    def test_stick_limits(self):
        self.assertEqual(stick(.15, -.15, .3), (150, -150, 500, 300))
        self.assertEqual(stick(1, 0, -1, 1), (300, 0, 650, -300))


if __name__ == '__main__': unittest.main()
