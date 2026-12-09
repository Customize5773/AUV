import math,pathlib,unittest
from types import SimpleNamespace as NS
from auv_autonomy.pixhawk_sensors import PixhawkSensorAdapter
from auv_autonomy.state_estimation import StateEstimator

def imu(**kw):
    d=dict(xgyro=0,ygyro=0,zgyro=0,xacc=0,yacc=0,zacc=-1000,xmag=200,ymag=0,zmag=450,get_type=lambda:'RAW_IMU');d.update(kw);return NS(**d)
def prs(h=1013.25+60,t='SCALED_PRESSURE2'):return NS(press_abs=h,get_type=lambda:t)

class T(unittest.TestCase):
    def test_normal_and_estimator(self):
        a=PixhawkSensorAdapter();e=StateEstimator(use_dvl=False);ok=False
        for i in range(10):
            a.ingest(imu(),.05*i);a.ingest(prs(),.05*i);p=a.packet(.05*i)
            ok=e.update(p)
        self.assertTrue(ok);self.assertNotIn('dvl',p)
        self.assertAlmostEqual(p['accel'][2],9.80665,places=3);self.assertAlmostEqual(p['mag'][2],-45,places=3)
        self.assertAlmostEqual(p['pressure_pa'],107325.);self.assertAlmostEqual(e.z,-.61,delta=.02)
    def test_surface_tare(self):
        # 8 Des: udara lokal 98380 Pa; tanpa tare kedalaman salah ~0,3 m
        e=StateEstimator(use_dvl=False,surface_pa=None);a=PixhawkSensorAdapter()
        for i,h in enumerate([983.8]*5+[983.8+98.1]*60):
            a.ingest(imu(),.05*i);a.ingest(prs(h),.05*i);e.update(a.packet(.05*i))
        self.assertAlmostEqual(e.surface_pa,98380.);self.assertAlmostEqual(e.z,-1.,delta=.02)
    def test_stale(self):
        a=PixhawkSensorAdapter();a.ingest(imu(),0);a.ingest(prs(),0)
        self.assertIsNotNone(a.packet(.2));self.assertIsNone(a.packet(.3));self.assertEqual(a.reason,'stale_imu')
        a.ingest(imu(),.3);self.assertIsNone(a.packet(.31));self.assertEqual(a.reason,'stale_pressure')
    def test_out_of_range_rejected(self):
        a=PixhawkSensorAdapter()
        a.ingest(imu(xmag=0,ymag=0,zmag=0),0);a.ingest(prs(5000),0)
        self.assertIsNone(a.packet(0));a.ingest(imu(xgyro=float('nan')),0);self.assertIsNone(a.packet(0))
    def test_bad_sample_keeps_old_then_ages(self):
        a=PixhawkSensorAdapter();a.ingest(imu(),0);a.ingest(prs(),0);a.ingest(prs(5000),.2)
        self.assertIsNone(a.packet(.3))
    def test_pressure2_missing_no_silent_fallback(self):
        a=PixhawkSensorAdapter();a.ingest(imu(),0);a.ingest(prs(t='SCALED_PRESSURE'),0)
        self.assertIsNone(a.packet(0));self.assertEqual(a.reason,'missing_pressure')
        b=PixhawkSensorAdapter(allow_internal_pressure=True);b.ingest(imu(),0);b.ingest(prs(t='SCALED_PRESSURE'),0)
        self.assertIsNotNone(b.packet(0))
    def test_second_imu_ignored(self):
        a=PixhawkSensorAdapter();a.ingest(imu(get_type=lambda:'SCALED_IMU2'),0);a.ingest(prs(),0)
        self.assertIsNone(a.packet(0));self.assertEqual(a.reason,'missing_imu')
    def test_receive_only(self):
        src=pathlib.Path(__file__).parents[1].joinpath('auv_autonomy/pixhawk_sensors.py').read_text()
        for w in ('import pymavlink','mavutil','.send','command_long','param_set','arm_disarm','import rclpy'):self.assertNotIn(w,src)
