import math,unittest
from auv_autonomy.video_mission import VideoController,VideoParams
from auv_autonomy.state_estimation import StateEstimator


def simulate(c,dt=.05,limit=120.):
    """Ideal kinematic plant: commands integrate directly into depth and yaw."""
    z=yaw=0.;t=0.;swim=None
    while t<limit and c.state not in('DONE','ABORT'):
        vx,_,vz,wz=c.command((0,0,z,yaw),t)
        z+=vz*dt;yaw+=wz*dt;t+=dt
    return t


class VideoTest(unittest.TestCase):
    def test_sequence_and_timing(self):
        c=VideoController();t=simulate(c)
        self.assertEqual([h['state'] for h in c.history],['DIVE','OUT','TURN','BACK','SURFACE','STOP','DONE'])
        times={h['state']:h['time'] for h in c.history}
        self.assertGreaterEqual(times['SURFACE']-times['DIVE'],20.)
        self.assertTrue(30<t<45,t)

    def test_turn_is_clockwise_180(self):
        c=VideoController();yaw=z=0.;t=0.;turned=0.;rates=[]
        while t<120 and c.state not in('DONE','ABORT'):
            _,_,vz,wz=c.command((0,0,z,yaw),t);z+=vz*.05
            if c.state=='TURN':rates.append(wz);turned+=wz*.05
            yaw+=wz*.05;t+=.05
        self.assertTrue(max(rates)<=0 and min(rates)<0)
        self.assertAlmostEqual(turned,-math.pi,delta=.08)

    def test_bad_params_and_data(self):
        for bad in (dict(depth_m=0),dict(forward_s=float('nan')),dict(forward_speed=2),dict(forward_s=2)):
            with self.assertRaises(ValueError):VideoController(VideoParams(**bad))
        c=VideoController();c.command((0,0,0,0),0)
        self.assertEqual(c.command((0,0,float('nan'),0),.1),(0.,0.,0.,0.));self.assertEqual(c.state,'ABORT')

    def test_dive_timeout_aborts(self):
        c=VideoController();c.command((0,0,0,0),0)
        self.assertEqual(c.command((0,0,0,0),13),(0.,0.,0.,0.));self.assertEqual(c.reason,'dive_timeout')

    def test_estimator_valid_without_dvl(self):
        e=StateEstimator(use_dvl=False);ok=False
        for i in range(10):
            ok=e.update(dict(time=.05*i,gyro=[0,0,0],accel=[0,0,9.81],mag=[20,0,-45],pressure_pa=101325+6000))
        self.assertTrue(ok,e.reason);self.assertAlmostEqual(e.z,-6000/9810,delta=.05)
        self.assertFalse(StateEstimator().update(dict(time=0.,gyro=[0,0,0],accel=[0,0,9.81],mag=[20,0,-45],pressure_pa=101325)))
