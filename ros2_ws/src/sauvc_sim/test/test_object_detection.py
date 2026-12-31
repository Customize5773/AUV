import json
from pathlib import Path
import unittest
import numpy as np
from sauvc_sim.object_detection import detect_objects, components


class ObjectsTest(unittest.TestCase):
    def frame(self):
        return np.zeros((240, 320, 3), dtype=np.uint8)

    def detect(self, frame, camera='front', arena='finals'):
        result = detect_objects(frame.tobytes(), 320, 240, 960, 'rgb8', camera, arena)
        json.dumps(result)
        return result

    def test_payload_ball_requires_one_complete_round_candidate(self):
        frame=self.frame()
        y,x=np.ogrid[:240,:320]
        frame[(x-120)**2+(y-100)**2<16**2]=220
        self.assertEqual([o['label'] for o in self.detect(frame,'bottom')['detections']],['payload_ball'])
        frame[(x-180)**2+(y-100)**2<16**2]=220
        self.assertEqual(self.detect(frame,'bottom')['detections'],[])

    def gate(self, colours=((210, 5, 5),(5, 190, 15))):
        a = self.frame()
        for x, colour in zip((80,240), colours):
            for y in (50,75,100,125,150):
                a[y:y+8,x:x+4] = colour
        return a

    def test_blurred_single_pixel_blue_pole_survives_without_blue_background_false_positive(self):
        image=np.full((240,320,3),150,dtype=np.uint8)
        image[60:160,160:161]=(20,69,142)
        blurred=(sum(np.roll(image.astype(float),i,axis=1) for i in (-1,0,1))/3).astype(np.uint8)
        objects=self.detect(blurred)['detections']
        pole=next(o for o in objects if o['label']=='blue_flare')
        self.assertEqual(pole['bbox'][1:4:2],[60,160])
        background=np.full_like(image,(100,130,170))
        self.assertEqual(self.detect(background)['detections'],[])
        background[60:160,100:150]=(20,69,142)
        self.assertNotIn('blue_flare',[o['label'] for o in self.detect(background)['detections']])

    def test_tinted_water_beside_coloured_poles_does_not_create_blue_halos(self):
        for colour in ((140,40,40),(140,90,20),(150,140,20),(40,140,40),(40,60,70)):
            image=np.full((240,320,3),(50,100,130),dtype=np.uint8)
            image[60:160,100:112]=colour
            self.assertNotIn('blue_flare',[o['label'] for o in self.detect(image)['detections']])
            # This real local blue peak is too desaturated for the strict blue mask.
            image[60:160,240:241]=(40,100,145)
            blue=[o for o in self.detect(image)['detections'] if o['label']=='blue_flare']
            self.assertEqual([o['bbox'] for o in blue],[[240,60,241,160]])

    def test_square_markers_do_not_become_flares_and_separate_flare_remains(self):
        image=self.frame()
        image[30:70,40:43]=(5,45,210);image[30:70,240:243]=(5,45,210)
        image[45:70,80:82]=(5,45,210);image[45:70,200:202]=(5,45,210)
        image[110:220,150:153]=(5,45,210)
        objects=self.detect(image)['detections']
        self.assertEqual(sum(o['label']=='surfacing_square' for o in objects),1)
        flares=[o for o in objects if o['label']=='blue_flare']
        self.assertEqual(len(flares),1)
        self.assertEqual(flares[0]['bbox'],[150,110,153,220])

    def test_blurred_cropped_blue_pole_is_not_promoted_to_a_complete_target(self):
        image=np.full((240,320,3),150,dtype=np.uint8)
        image[:100,160:161]=(20,69,142)
        blurred=(sum(np.roll(image.astype(float),i,axis=1) for i in (-1,0,1))/3).astype(np.uint8)
        self.assertNotIn('blue_flare',[o['label'] for o in self.detect(blurred)['detections']])

    def test_navigation_gate_needs_both_striped_posts(self):
        a = self.gate()
        d = self.detect(a)['detections']
        self.assertEqual([x['label'] for x in d], ['navigation_gate'])
        self.assertAlmostEqual(d[0]['error_normalized'][0], 0, delta=.03)
        self.assertEqual(d[0]['stripe_count'], [5,5])
        a[:,240:244] = 0
        self.assertNotIn('navigation_gate', [x['label'] for x in self.detect(a)['detections']])

    def test_reverse_gate_and_shaded_stripes(self):
        a = self.gate(((5,100,8),(110,5,5)))
        self.assertIn('navigation_gate', [x['label'] for x in self.detect(a)['detections']])

    def test_solid_poles_do_not_form_a_gate(self):
        a = self.frame(); a[40:160,80:84]=(210,5,5);a[40:160,240:244]=(5,190,15)
        self.assertNotIn('navigation_gate', [x['label'] for x in self.detect(a)['detections']])

    def test_background_red_drum_does_not_shift_gate_post(self):
        a=self.gate()
        a[85:101,82:112]=(210,5,5)
        gate=next(o for o in self.detect(a)['detections'] if o['label']=='navigation_gate')
        self.assertEqual(gate['span_px'],160.)

    def test_four_flare_colours_are_distinct_and_stripes_are_not_flares(self):
        a = self.frame()
        for x, colour in [(30,(220,90,5)),(100,(5,45,210)),(180,(210,5,5)),(250,(220,190,5))]:
            a[50:180,x:x+4] = colour
        self.assertEqual({x['label'] for x in self.detect(a)['detections']},
                         {'orange_flare','blue_flare','red_flare','yellow_flare'})
        self.assertFalse(any(x['label'].endswith('_flare') for x in self.detect(self.gate())['detections']))

    def test_floor_lane_line_is_not_blue_flare(self):
        a = self.frame()
        for y in range(120, 240):  # garis lantai: lebar 3 px di ujung jauh -> 24 px di bawah gambar
            w = 3 + (y-120)*21//119
            a[y, 160-w//2:160-w//2+w] = (5, 45, 210)
        self.assertFalse(any(x['label'].endswith('_flare') for x in self.detect(a)['detections']))
        a[60:180, 250:254] = (5, 45, 210)
        self.assertEqual([x['label'] for x in self.detect(a)['detections']], ['blue_flare'])

    def test_front_blue_drum_hint_from_solid_blob_only(self):
        a = self.frame()
        a[150:190, 100:150] = (5, 45, 210)
        self.assertIn('blue_drum_hint', [x['label'] for x in self.detect(a)['detections']])
        self.assertNotIn('blue_drum_hint', [x['label'] for x in self.detect(a, 'bottom')['detections']])
        b = self.frame()
        for y in range(120, 240):
            w = 3 + (y-120)*21//119
            b[y, 160-w//2:160-w//2+w] = (5, 45, 210)
        self.assertNotIn('blue_drum_hint', [x['label'] for x in self.detect(b)['detections']])

    def test_qualification_reuses_orange_gate_without_flare_labels(self):
        d = self.detect(self.gate(((220,90,5),(220,90,5))), arena='qualification')
        self.assertEqual([x['label'] for x in d['detections']], ['qualification_gate'])

    def test_blue_and_red_drums_from_bottom_camera(self):
        a=self.frame(); yy,xx=np.indices(a.shape[:2])
        a[(xx-90)**2+(yy-120)**2 <= 30**2]=(5,40,210)
        a[(xx-230)**2+(yy-120)**2 <= 30**2]=(210,5,5)
        d=self.detect(a,'bottom')['detections']
        self.assertEqual({x['label'] for x in d}, {'blue_drum','red_drum'})
        blue=next(x for x in d if x['label']=='blue_drum')
        self.assertEqual(blue['center_px'],[90,120])
        self.assertLess(blue['error_normalized'][0],0)
        self.assertFalse(blue['partial'])
        self.assertFalse(any(x['label'].endswith('_flare') for x in self.detect(a)['detections']))

    def test_water_full_blue_frame_partial_circle_and_small_dot_are_not_drums(self):
        for colour in ((140,191,217),(5,40,210)):
            a=self.frame();a[:]=colour
            self.assertEqual(self.detect(a,'bottom')['detections'],[])
        a=self.frame();yy,xx=np.indices(a.shape[:2])
        a[xx**2+(yy-120)**2 <= 30**2]=(5,40,210)
        a[(xx-200)**2+(yy-120)**2 <= 5**2]=(5,40,210)
        self.assertEqual(self.detect(a,'bottom')['detections'],[])

    def test_rgb_bgr_and_padded_rows_give_same_result(self):
        a=self.gate(); expected=self.detect(a)
        padded=np.zeros((240,964),dtype=np.uint8)
        padded[:,:960]=a[:,:,::-1].reshape(240,960)
        self.assertEqual(expected,detect_objects(padded.tobytes(),320,240,964,'bgr8'))

    def test_invalid_frame_and_context(self):
        for args in [(b'',320,240,960),(b'',0,240,960),(b'',320,0,960)]:
            self.assertFalse(detect_objects(*args)['valid_image'])
        self.assertFalse(detect_objects(b'',320,240,960,'mono8')['valid_image'])
        with self.assertRaises(ValueError):
            detect_objects(b'',320,240,960,camera='unknown')

    def test_dim_yellow_and_blurred_red_do_not_become_orange(self):
        a=self.frame()
        a[50:180,30:34]=(71,66,8)
        a[50:180,100:104]=(153,94,94)
        a[50:180,180:184]=(220,90,5)
        self.assertEqual({o['label'] for o in self.detect(a)['detections']},
                         {'yellow_flare','red_flare','orange_flare'})

    def test_components_preserve_thin_connected_pixels_and_separate_objects(self):
        a=np.eye(12,dtype=bool)
        self.assertEqual(components(a),[{'bbox':[0,0,12,12],'area_px':12}])
        a=np.zeros((20,30),dtype=bool);a[1:15,2]=True;a[1:15,20]=True
        self.assertEqual(len(components(a)),2)


if __name__ == '__main__':
    unittest.main()


def test_pickup_geometry_uses_shaded_wall_below_bright_red_base():
    from sauvc_sim.object_detection import drum_floor_edge
    rgb=np.zeros((160,220,3),dtype=np.uint8)
    rgb[30:120,20:200]=(116,17,18)
    rgb[30:90,20:200]=(236,44,44)
    red=rgb[:,:,0]>0
    points=drum_floor_edge(rgb,red)
    assert len(points)>=10
    assert all(20<=x<200 and abs(y-90)<=2 for x,y in points)
    rgb[red]=(116,17,18)
    assert drum_floor_edge(rgb,red)==[]


def test_compact_pickup_selects_only_one_ball_surrounded_by_red():
    image = np.zeros((180, 240, 3), dtype=np.uint8)
    y, x = np.indices(image.shape[:2])
    image[15:105, 65:155] = (220, 15, 15)
    for cx in (45, 195):
        image[(x-cx)**2 + (y-145)**2 <= 13**2] = 205

    def balls():
        report = detect_objects(image.tobytes(), 240, 180, 720, camera='bottom', pickup_geometry=True)
        return [obj['center_px'] for obj in report['detections'] if obj['label']=='payload_ball']

    assert balls() == []
    image[(x-90)**2 + (y-60)**2 <= 13**2] = 205
    assert balls() == [[90., 60.]]
    image[(x-132)**2 + (y-60)**2 <= 13**2] = 205
    assert balls() == []


def test_compact_pickup_under_vehicle_reflections_in_gazebo():
    # Same reconstructed pose at 220 s, with the payload present or removed.
    fixture = Path(__file__).with_name('fixtures') / 'compact-drum-pickup.npz'
    with np.load(fixture) as frames:
        for scene in ('with_ball', 'empty'):
            rgb = frames[scene]
            height, width, _ = rgb.shape
            result = detect_objects(rgb.tobytes(), width, height, width * 3,
                                    camera='bottom', pickup_geometry=True)
            balls = [obj for obj in result['detections'] if obj['label'] == 'payload_ball']
            if scene == 'empty':
                assert balls == []
            else:
                assert len(balls) == 1
                # The independently projected ball centre is (319.87, 58.42).
                np.testing.assert_allclose(balls[0]['center_px'], [319.87, 58.42], atol=2.)
