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
        c = decide([gate(-480)])  # gate di KANAN terbaca negatif -> tetap putar kanan (yaw +)
        self.assertGreater(c.forward, 0); self.assertAlmostEqual(c.yaw, .15); self.assertEqual(c.lateral, 0)
        self.assertLess(decide([gate(480)]).yaw, 0)  # gate di kiri -> putar kiri
        self.assertAlmostEqual(decide([gate(-5000)]).yaw, .3)  # dibatasi gate_gain

    def test_gate_gone_means_stop(self):
        self.assertEqual(decide([]), Command())

    def test_suar_outside_band_forward(self):
        for x in (20, -20):
            c = decide([suar(x)])
            self.assertGreater(c.forward, 0); self.assertEqual(c.lateral, 0)

    def test_suar_inside_band_sways_away(self):
        c = decide([suar(-10)]); self.assertEqual(c.forward, 0); self.assertLess(c.lateral, 0)   # suar agak kanan -> geser kiri
        c = decide([suar(10)]); self.assertEqual(c.forward, 0); self.assertGreater(c.lateral, 0)  # suar agak kiri -> geser kanan
        self.assertGreater(decide([suar(10)], Params(sway_dir=1)).lateral, 0)

    def test_gate_and_suar_together(self):
        c = decide([gate(-480), suar(-5)])
        self.assertEqual(c.forward, 0); self.assertLess(c.lateral, 0); self.assertGreater(c.yaw, 0)
        c = decide([gate(-480), suar(100)])
        self.assertGreater(c.forward, 0); self.assertEqual(c.lateral, 0); self.assertGreater(c.yaw, 0)

    def test_stale_means_stop(self):
        self.assertEqual(decide([gate(0)], age=.6), Command())

    def test_tracker_lock_follow_hold(self):
        from auv_autonomy.control import Tracker
        t, g = Tracker(alpha=1.), lambda x, s=.5: Detection('gate', x, W, s)
        self.assertEqual(t.update([], 0, [g(440, .99)]), [])                          # kotak mentah saja tidak mengunci
        self.assertEqual([d.x for d in t.update([g(20, .9)], 0, [g(20), g(440)])], [20])  # kunci dari terverifikasi
        self.assertEqual([d.x for d in t.update([], .1, [g(440, .99), g(60)])], [60])  # ikuti kotak mentah terdekat
        self.assertEqual([d.x for d in t.update([], .3, [g(440, .99)])], [60])         # hilang sebentar: tahan
        self.assertEqual(t.update([], .9, [g(440, .99)]), [])                          # hilang > 0,5 s: lepas
        t2 = Tracker(alpha=.5)
        t2.update([g(0)], 0); self.assertEqual([d.x for d in t2.update([], .1, [g(100)])], [50])  # dihaluskan

    def test_verify_in_box_uses_crop(self):
        import numpy as np
        from auv_autonomy.perception import verify_in_box
        seen = []
        def fake(crop):  # tiang di kolom 20 dan 180 potongan, bila potongan cukup lebar
            seen.append(crop.shape)
            return [dict(u_left_inner=20, u_right_inner=180)] if crop.shape[1] >= 200 else []
        img = np.full((1080, 1920, 3), (0, 128, 255), np.uint8)  # oranye jenuh: lolos cek warna tiang
        ok, small = verify_in_box(img, [dict(bbox=[1000, 100, 1200, 500], score=.9), dict(bbox=[0, 0, 100, 100], score=.9)], fake)
        self.assertTrue(ok['alignment_valid']); self.assertEqual(ok['target_u'], 980 + 100)  # potongan mulai 980 (margin 10%)
        self.assertFalse(small['alignment_valid']); self.assertEqual(small['alignment_reason'], 'no_post_pair_in_box')

    def test_verify_real_detect_gate_ignores_feet_and_clutter(self):
        # kamera kapal 16 Des: kaki diagonal + benda oranye di dalam gate melebarkan "tiang" -> semua kotak ditolak
        import numpy as np
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'vision-test/benchmark'))
            from opencv_gate import detect_gate
        except ImportError:
            self.skipTest('vision-test/benchmark/opencv_gate.py tidak ada')
        import cv2
        from auv_autonomy.perception import verify_in_box
        img = np.full((1080, 1920, 3), 90, np.uint8)
        orange = (0, 128, 255)
        for x in (800, 1100):  # tiang 16 px, tinggi 420
            img[400:820, x:x + 16] = orange
            cv2.line(img, (x - 60, 840), (x + 70, 800), orange, 14)  # kaki diagonal
        img[700:760, 860:1000] = orange  # kotak oranye di dalam gate
        crop = lambda c: detect_gate(c, min_column_ratio=.15)
        row, = verify_in_box(img, [dict(bbox=[780, 390, 1135, 850], score=.9)], crop)
        self.assertTrue(row['alignment_valid'], row['alignment_reason'])
        self.assertAlmostEqual(row['target_u'], (816 + 1100) / 2, delta=4)
        # lengan/kulit dalam bayangan (16 Des: HSV ~ 16,100,85) lolos HSV opencv_gate tapi bukan tiang gate
        dull = np.full((1080, 1920, 3), 90, np.uint8)
        skin = cv2.cvtColor(np.uint8([[[16, 100, 85]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()
        for x in (800, 1100):
            dull[400:820, x:x + 16] = skin
        row, = verify_in_box(dull, [dict(bbox=[780, 390, 1135, 850], score=.9)], crop)
        self.assertEqual(row['alignment_reason'], 'post_colour_dull')

    def test_find_post_pair_far_faint_posts(self):
        # gate jauh kolam 29 Des: tiang 5 px, S~45 (mask HSV kosong) tapi lebih merah (Lab a) dari air
        import numpy as np
        import cv2
        from auv_autonomy.perception import find_post_pair, verify_in_box
        hsv = lambda h, s, v: cv2.cvtColor(np.uint8([[[h, s, v]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()
        img = np.full((1080, 1920, 3), hsv(88, 70, 150), np.uint8)
        for x in (900, 1080):
            img[300:700, x:x + 5] = hsv(10, 30, 135)
        box = [dict(bbox=[890, 290, 1090, 710], score=.9)]
        row, = verify_in_box(img, box, find_post_pair)
        self.assertTrue(row['alignment_valid'], row['alignment_reason'])
        self.assertAlmostEqual(row['target_u'], 992, delta=10)
        row, = verify_in_box(img, box, lambda c: find_post_pair(c, faint=0))
        self.assertFalse(row['alignment_valid'])
        img[300:700, 1080:1085] = hsv(88, 70, 150)  # satu tiang + kaki perenang di tengah kotak
        img[300:700, 990:995] = hsv(10, 30, 135)
        row, = verify_in_box(img, box, find_post_pair)
        self.assertFalse(row['alignment_valid'])

    def test_find_post_pair_pool_tilted_posts(self):
        # kolam 29 Des: tiang pucat (S~90) miring, kaki + tepi garis lantai menyatu dengan tiang
        import numpy as np
        import cv2
        from auv_autonomy.perception import find_post_pair, verify_in_box
        post = cv2.cvtColor(np.uint8([[[10, 90, 190]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()
        img = np.full((1080, 1920, 3), (200, 190, 120), np.uint8)
        for x0, x1 in ((800, 760), (1100, 1150)):  # miring ~6 derajat
            cv2.line(img, (x0, 380), (x1, 820), post, 16)
            cv2.line(img, (x1 - 70, 850), (x1 + 70, 800), post, 12)  # kaki
        cv2.line(img, (600, 830), (1300, 830), post, 6)  # tepi garis lantai
        row, = verify_in_box(img, [dict(bbox=[740, 370, 1170, 860], score=.9)], find_post_pair)
        self.assertTrue(row['alignment_valid'], row['alignment_reason'])
        self.assertAlmostEqual(row['target_u'], (780 + 1125) / 2, delta=25)
        skin = cv2.cvtColor(np.uint8([[[16, 100, 85]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()  # lengan di bayangan
        dull = np.full((1080, 1920, 3), (200, 190, 120), np.uint8)
        for x in (800, 1100):
            dull[400:820, x:x + 16] = skin
        row, = verify_in_box(dull, [dict(bbox=[780, 390, 1135, 850], score=.9)], find_post_pair)
        self.assertEqual(row['alignment_reason'], 'post_colour_dull')

    def test_stick_limits(self):
        # mixer CUSTOM_7T: putar dikirim lewat y, sway kanan lewat r
        self.assertEqual(stick(.15, -.15, .3), (150, 300, 500, -150))
        self.assertEqual(stick(1, 0, -1, 1), (300, -300, 650, 0))
        self.assertEqual(stick(lateral=.2), (0, 0, 500, 200))


if __name__ == '__main__': unittest.main()


def test_to_detections_maps_classes():
    from auv_autonomy.perception import to_detections
    raw = [dict(class_id=4, bbox=[900, 0, 1000, 10], score=.8), dict(class_id=1, bbox=[0, 0, 100, 10], score=.6)]
    d = to_detections(raw, {4: 'suar', 1: 'red_flare'})
    assert [x.label for x in d] == ['suar', 'red_flare'] and d[0].x == 1920 / 2 - 950
