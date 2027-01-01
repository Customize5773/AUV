"""Logika auv_real tanpa ROS: mixer stick (netral basi, dorongan selam, loop depth/heading) dan urutan misi."""
from auv_real.logic import NEUTRAL, Mission, StickMixer
from auv_autonomy.control import Detection


def test_mixer_stale_and_dive_push():
    m = StickMixer()
    assert m.compute(10., (.15, 0., 0.), 9., None, None, 0., 0., None, None, 0.) == NEUTRAL  # cmd basi > 0,5 s
    z = [m.compute(10. + i / 20, (0., 0., 0.), 10. + i / 20, .5, 0., 10. + i / 20, 380., None, None, 0.)[2]
         for i in range(40)]
    assert z[0] > 120 and z[-1] == 120  # turun (z < 500), slew lalu dorongan tetap 380
    x, y, z, r = m.compute(20., (.15, 0., 0.), 20., .5, .5, 20., 0., None, None, 0.)
    assert (x, z) == (150, 500)  # di dalam deadband: ALT_HOLD menahan


def test_mixer_heading_turns_right():
    m = StickMixer()
    x, y, z, r = m.compute(1., (0., 0., 0.), 1., None, None, 0., 0., 90., 0., 1.)
    assert y > 0  # Y_FROM = yaw: target kanan -> putar kanan


def test_mission_dive_then_qual_then_finish():
    ms = Mission(depth=.5, dive_push=380., dive_timeout=20.)
    assert ms.step(0., False, None, 0., [], 9.)['state'] == 'IDLE'
    o = ms.step(1., True, 0., 0., [], 9.)
    assert o['state'] == 'DIVE' and o['push'] == 380. and o['depth_target'] == .5 and o['cmd'] == (0., 0., 0.)
    o = ms.step(2., True, .4, 0., [], 9.)
    assert o['state'].startswith('QUAL:CRUISE') and o['push'] == 0. and o['cmd'][0] > 0
    gate = [Detection('gate', 0., 1920., .9)]
    for t in range(3, 6):
        ms.step(float(t), True, .5, 0., gate, 0.)
    o = ms.step(7.5, True, .5, 0., [], 9.)
    assert 'PASS' in o['state']
    o = ms.step(20., True, .5, 0., [], 9.)  # selesai PASS -> U-turn ke heading 180
    assert 'TURN' in o['state'] and o['heading_target'] is not None
    o = ms.step(50., True, .5, 0., [], 9.)  # heading tak berubah > turn_s -> ABORT -> finished
    assert o['finished'] and 'ABORT' in o['state']
    assert ms.step(201., False, None, 0., [], 9.)['state'] == 'IDLE'  # switch OFF -> siap run baru


def test_mission_turn_s_knob():
    ms = Mission(depth=.5, turn_s=60.)
    ms.step(0., True, 0., 0., [], 9.)
    ms.step(1., True, .5, 0., [], 9.)
    assert ms.qual.turn_s == 60. and ms.qual.leg_s == 90.


def test_mission_flare_task_is_opt_in():
    from auv_real.logic import detections_from
    assert Mission().task == 'qual'
    ms = Mission(depth=.5, task='flare', order=['blue_flare'])
    ms.step(0., True, 0., 0., [], 9.)
    o = ms.step(1., True, .5, 0., detections_from([dict(label='blue_flare', x=0., width=1920., h=900.)]), 0.)
    assert o['state'] == 'FLARE:APPROACH:0' and o['cmd'][0] > 0 and ms.qual.last[0].height == 900.
