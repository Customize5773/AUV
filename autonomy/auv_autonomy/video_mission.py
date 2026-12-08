"""SAUVC video mode: dive, straight out, 180 deg CW turn, straight back, surface. Heading (IMU) and depth (pressure) only."""
import math
from dataclasses import dataclass
from auv_autonomy.geometry import wrap


@dataclass
class VideoParams:
    depth_m: float = .6            # target depth, positive down
    dive_timeout_s: float = 12.
    forward_s: float = 13.          # per leg, time based
    forward_speed: float = .3      # m/s command; calibrate on real vehicle
    turn_rate: float = .5          # rad/s, magnitude (turn is clockwise)
    heading_kp: float = 1.6
    surface_timeout_s: float = 12.
    min_swim_s: float = 20.        # untethered swim lower bound (dive start -> surface start)

    def validate(self):
        for k,v in vars(self).items():
            if not math.isfinite(v) or v<=0:raise ValueError('invalid '+k)
        if not .2<=self.depth_m<=1.5:raise ValueError('depth_m outside .2-1.5')
        if self.forward_speed>.6 or self.turn_rate>.7:raise ValueError('speed/turn above vehicle limit')
        if 2*self.forward_s+math.pi/self.turn_rate<self.min_swim_s:raise ValueError('planned swim shorter than min_swim_s')


class VideoController:
    def __init__(self,params=None):
        self.p=params or VideoParams();self.p.validate()
        self.state='WAIT_READY';self.reason='';self.since=0.;self.started=None
        self.heading=None;self.turn_progress=0.;self.last_yaw=None;self.history=[]

    def change(self,state,t,reason=''):
        self.state,self.since,self.reason=state,t,reason;self.history.append(dict(state=state,time=t,reason=reason))

    def command(self,pose,t):
        """pose=(x,y,z,yaw); x,y ignored. Returns (vx,vy,vz,yaw_rate)."""
        _,_,z,yaw=pose
        if not all(math.isfinite(v) for v in (z,yaw,t)):
            if self.state not in ('DONE','ABORT'):self.change('ABORT',t,'invalid_state')
        if self.state in ('DONE','ABORT'):return (0.,0.,0.,0.)
        p=self.p
        if self.started is None:
            self.started=t;self.heading=yaw;self.change('DIVE',t)
        vz=max(-.2,min(.2,(-p.depth_m-z)*1.5));vx=yaw_rate=0.
        hold=lambda:max(-.4,min(.4,p.heading_kp*wrap(self.heading-yaw)))
        if self.state=='DIVE':
            if abs(z+p.depth_m)<.05:self.change('OUT',t)
            elif t-self.since>p.dive_timeout_s:self.change('ABORT',t,'dive_timeout');return (0.,0.,0.,0.)
        elif self.state in ('OUT','BACK'):
            vx=p.forward_speed;yaw_rate=hold()
            if t-self.since>=p.forward_s:
                if self.state=='OUT':self.turn_progress=0.;self.last_yaw=yaw;self.change('TURN',t)
                else:self.change('SURFACE',t)
        elif self.state=='TURN':
            self.turn_progress+=wrap(yaw-self.last_yaw);self.last_yaw=yaw
            remaining=-math.pi-self.turn_progress   # negative yaw = clockwise (ENU, z up)
            yaw_rate=max(-p.turn_rate,min(0.,remaining*1.8))
            if remaining>-.05:self.heading=wrap(self.heading+math.pi);self.change('BACK',t)
            elif t-self.since>2*math.pi/p.turn_rate+5:self.change('ABORT',t,'turn_timeout');return (0.,0.,0.,0.)
        elif self.state=='SURFACE':
            vz=max(-.2,min(.2,(-.05-z)*1.5))
            if z>=-.06:self.change('STOP',t)
            elif t-self.since>p.surface_timeout_s:self.change('ABORT',t,'surface_timeout');return (0.,0.,0.,0.)
        elif self.state=='STOP':
            if t-self.since>=1.:self.change('DONE',t)
            return (0.,0.,0.,0.)
        return (vx,0.,vz,yaw_rate)
