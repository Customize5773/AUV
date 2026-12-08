import pathlib,unittest
from auv_autonomy.thruster_output import ThrusterGate

OK=[.1]*7
def out(g,cmd=OK,ct=0.,now=.1,**kw):
    k=dict(armed=True,kill=False,estimator_valid=True);k.update(kw);return g.output(cmd,ct,now,**k)

class T(unittest.TestCase):
    def test_pass_through(self):self.assertEqual(out(ThrusterGate()),OK)
    def test_each_safety_zeroes(self):
        for kw,reason in ((dict(armed=False),'disarmed'),(dict(kill=True),'kill'),(dict(estimator_valid=False),'estimator_invalid'),
                          (dict(now=.6),'stale_command'),(dict(cmd=[.1]*6),'invalid_command'),(dict(cmd=[.1]*6+[float('nan')]),'invalid_command'),
                          (dict(cmd=[.1]*6+[1.5]),'invalid_command'),(dict(cmd=None),'stale_command')):
            g=ThrusterGate();self.assertEqual(out(g,**kw),[0.]*7,kw);self.assertEqual(g.reason,reason)
    def test_kill_latches_until_reset(self):
        g=ThrusterGate();out(g,kill=True);self.assertEqual(out(g),[0.]*7)
        g.reset_kill();self.assertEqual(out(g),OK)
    def test_pwm(self):
        g=ThrusterGate(reverse=(True,)+(False,)*6);self.assertEqual(g.pwm([1,-1,0,.5,0,0,0]),[1100,1100,1500,1700,1500,1500,1500])
    def test_no_transmit_symbols(self):
        src=pathlib.Path(__file__).parents[1].joinpath('auv_autonomy/thruster_output.py').read_text()
        for w in ('mavlink','mavutil','.send','command_long','arducopter_arm','import rclpy'):self.assertNotIn(w,src)
