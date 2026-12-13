"""Pressure + gyro/magnetometer AHRS + bottom-track DVL dead reckoning.

Inputs are noisy sensor measurements, never pose/orientation ground truth.
The deployment mark supplies the initial XY prior; a surveyed qualification gate
can correct translation during the outbound camera approach.
"""
from sauvc_sim.vehicle_geometry import qualification_start_x
import math


def wrap(a): return math.atan2(math.sin(a),math.cos(a))


DEPTH_W=4.  # rad/s: tinggi = ikut tekanan lebih cepat (noise naik), rendah = lebih percaya akselerometer


class StateEstimator:
    def __init__(self, lane=1, lateral_offset=0., density=1000., gravity=9.81,edition='2026',arena='qualification',calibrate_dvl=False,prior_error=(0.,0.),use_dvl=True,surface_pa=101325.):
        self.use_dvl=use_dvl
        self.surface_pa=surface_pa  # None: tare from the first pressure sample (vehicle must start at the surface)
        self.sensors=('gyro','accel','mag','dvl','pressure_pa') if use_dvl else ('gyro','accel','mag','pressure_pa')  # no-DVL: x,y stay at prior; only yaw/depth are valid
        if len(prior_error)!=2 or not all(math.isfinite(v) for v in prior_error):raise ValueError('invalid initial XY prior error')
        self.prior_error=prior_error
        self.arena=arena
        self.gate_y=None
        self.gate_stamp=-1.
        self.gate_innovation=None
        self.gate_confirmations=0
        self.gate_corrections=0
        from sauvc_sim.rules2027 import LANES
        self.y=(LANES[lane-1] if edition=='2027' else (4. if lane==1 else 12.))+lateral_offset
        self.gate_y=self.y-lateral_offset
        self.x=None
        if arena=='finals':
            # Surveyed deployment mark only; subsequent motion comes from sensors.
            self.x,self.y=(34.,.7) if edition=='2027' else (.7,8.)
        elif arena!='qualification':raise ValueError('invalid arena')
        self.y+=prior_error[1]
        if self.x is not None:self.x+=prior_error[0]
        self.z=0.
        self.roll=self.pitch=self.yaw=0.
        self.velocity=[0.,0.,0.]
        self.integration_velocity=[0.,0.,0.]
        self.body_force=(0.,0.)  # tanpa DVL: gaya thruster XY badan (N), diisi node dari /sauvc/thrusters
        self.model=None  # dict mass, linear_drag, quadratic_drag (dynamics.yaml)
        self.vz=0.;self.accel_bias=0.;self.last_pressure_t=None  # tanpa DVL: kedalaman = akselerometer + koreksi tekanan
        self.yaw_rate=0.
        self.density,self.gravity=density,gravity
        self.last=None
        self.initialized=False
        self.seen={}
        self.instruments={}
        self.reason='waiting_sensors'
        self.xy_variance=0.
        self.calibrating=calibrate_dvl
        self.dvl_bias=[0.,0.]
        self.bias_samples=0
        self.bias_m2=[0.,0.]

    @property
    def dvl_bias_uncertainty(self):
        """Two standard errors of the horizontal mean; assumes independent samples."""
        if self.bias_samples<2:return None
        return 2*math.sqrt(max(0.,sum(self.bias_m2))/(self.bias_samples*(self.bias_samples-1)))

    @property
    def calibration_ready(self):
        if not self.use_dvl:return True  # tanpa DVL tidak ada bias yang perlu dikalibrasi
        return self.bias_samples>=200 and self.dvl_bias_uncertainty<=.0004

    def finish_calibration(self):
        self.calibrating=False

    def update(self, packet):
        t=packet['time']
        if not self.use_dvl and 'dvl' in packet:packet={k:v for k,v in packet.items() if k!='dvl'}
        if not math.isfinite(t): raise ValueError('invalid sensor timestamp')
        if self.last is not None and t<=self.last:
            self.reason='nonmonotonic_sensors';return False
        dt=0. if self.last is None else t-self.last
        if dt>.25:
            self.reason='sensor_gap';self.last=t;return False
        for key in ('gyro','accel','mag','dvl'):
            if key in packet and (len(packet[key])!=3 or not all(math.isfinite(v) for v in packet[key])):
                raise ValueError('invalid '+key)
        if 'pressure_pa' in packet and not math.isfinite(packet['pressure_pa']):
            raise ValueError('invalid pressure')
        if 'pressure_pa' in packet and not 90000<packet['pressure_pa']<250000:
            raise ValueError('pressure outside instrument range')
        if 'mag' in packet and not 5<math.sqrt(sum(v*v for v in packet['mag']))<100:
            raise ValueError('invalid magnetic field')
        if 'dvl' in packet and math.sqrt(sum(v*v for v in packet['dvl']))>5:
            raise ValueError('DVL outside instrument range')
        for key in ('gyro','accel','mag','dvl','pressure_pa'):
            if key in packet:
                self.seen[key]=t;self.instruments[key]=packet[key]
        missing=next((k for k in self.sensors if t-self.seen.get(k,-1e6)>.25),None)
        if missing or packet.get('actuator_timeout'):
            self.reason='stale_'+(missing or 'actuator');self.last=t;return False
        if 'deployment_held' in packet and type(packet['deployment_held']) is not bool:
            raise ValueError('invalid deployment restraint state')
        if packet.get('deployment_held') is False and self.bias_samples:
            self.finish_calibration()
        if 'dvl' in packet:
            # Only an independent restraint signal establishes a stationary reference.
            # Vertical heave is allowed; never learn bias after mission activation.
            if (self.calibrating and packet.get('deployment_held') is True and math.hypot(*packet['dvl'][:2])<.02 and
                    math.sqrt(sum(v*v for v in self.instruments['gyro']))<.03):
                self.bias_samples+=1
                for i,m in enumerate(packet['dvl'][:2]):
                    delta=m-self.dvl_bias[i]
                    self.dvl_bias[i]+=delta/self.bias_samples
                    self.bias_m2[i]+=delta*(m-self.dvl_bias[i])
            measured=[v-(self.dvl_bias[i] if i<2 and self.bias_samples>=20 else 0.)
                      for i,v in enumerate(packet['dvl'])]
            # Integrating the feedback low-pass filter adds a speed-dependent position lag.
            self.integration_velocity=list(measured)
            a=1. if not self.initialized else 1-math.exp(-.05/.08)
            self.velocity=[v+a*(m-v) for v,m in zip(self.velocity,measured)]
        if not self.use_dvl and self.initialized and self.model:
            # ponytail: dead-reckoning model (gaya thruster - hambatan)/massa; arus air tidak terukur -> drift.
            # Kapal asli: kalibrasi mass/drag dari uji kolam, atau tambah koreksi landmark.
            m=self.model
            for i in (0,1):
                v=self.velocity[i]
                self.velocity[i]+=dt*(self.body_force[i]-m['linear_drag'][i]*v-m['quadratic_drag'][i]*v*abs(v))/m['mass']
            self.integration_velocity[:2]=self.velocity[:2]
        wx,wy,wz=self.instruments['gyro']
        cr,sr,cp=math.cos(self.roll),math.sin(self.roll),max(.2,math.cos(self.pitch))
        self.roll=wrap(self.roll+dt*(wx+math.tan(self.pitch)*(sr*wy+cr*wz)))
        self.pitch=max(-1.2,min(1.2,self.pitch+dt*(cr*wy-sr*wz)))
        self.yaw_rate=(sr*wy+cr*wz)/cp
        self.yaw=wrap(self.yaw+self.yaw_rate*dt)
        ax,ay,az=self.instruments['accel']
        stationary=math.sqrt(sum(v*v for v in self.velocity))<.05 and math.sqrt(wx*wx+wy*wy+wz*wz)<.05
        if not self.initialized or stationary:
            a=1. if not self.initialized else 1-math.exp(-dt/2.)
            self.roll+=a*wrap(math.atan2(ay,az)-self.roll)
            self.pitch+=a*(math.atan2(-ax,math.hypot(ay,az))-self.pitch)
        mx,my,mz=self.instruments['mag']
        cr,sr,cp,sp=math.cos(self.roll),math.sin(self.roll),math.cos(self.pitch),math.sin(self.pitch)
        heading=math.atan2(-(cr*my-sr*mz),cp*mx+sp*(sr*my+cr*mz))
        a=1. if not self.initialized else 1-math.exp(-dt/.4)
        self.yaw=wrap(self.yaw+a*wrap(heading-self.yaw))
        if self.x is None:
            # Hull touches the known starting wall; heading is measured by AHRS.
            self.x=qualification_start_x(self.yaw)+self.prior_error[0]
        vx,vy,vz=self.integration_velocity
        # Rotate DVL FLU velocity by the estimated full attitude.
        bx,by,bz=vx,cr*vy-sr*vz,sr*vy+cr*vz
        bx,bz=cp*bx+sp*bz,-sp*bx+cp*bz
        self.x+=dt*(bx*math.cos(self.yaw)-by*math.sin(self.yaw))
        self.y+=dt*(bx*math.sin(self.yaw)+by*math.cos(self.yaw))
        if self.use_dvl:
            self.z+=dt*bz
        elif self.initialized:
            # Gaya spesifik akselerometer ke sumbu vertikal dunia, gravitasi dan bias dikurangkan.
            fz=-sp*ax+sr*cp*ay+cr*cp*az
            self.vz+=dt*(fz-self.gravity-self.accel_bias)
            self.z+=dt*self.vz
        if 'pressure_pa' in packet or not self.initialized:
            if self.surface_pa is None:self.surface_pa=self.instruments['pressure_pa']
            depth=-(self.instruments['pressure_pa']-self.surface_pa)/(self.density*self.gravity)
            if self.use_dvl or not self.initialized:
                a=1. if not self.initialized else 1-math.exp(-.05/.12)
                self.z+=a*(depth-self.z)
            elif 'pressure_pa' in packet:
                # Filter komplementer 3 state (z, vz, bias accel), kutub rangkap tiga di -DEPTH_W rad/s.
                h=min(.2,t-self.last_pressure_t) if self.last_pressure_t is not None else .05
                e=depth-self.z;w=DEPTH_W
                self.z+=3*w*h*e;self.vz+=3*w*w*h*e;self.accel_bias-=w**3*h*e
            if 'pressure_pa' in packet:self.last_pressure_t=t
        self.xy_variance+=dt*(.003**2+.001**2*t)
        self.initialized=True
        self.last=t;self.reason=''
        return True

    def observe_gate(self, detection, stamp):
        """Translation fix from a surveyed qualification gate, with camera-age compensation."""
        if self.arena!='qualification' or self.last is None or not math.isfinite(stamp) or stamp<=self.gate_stamp:return False
        self.gate_stamp=stamp
        age=self.last-stamp
        if detection is None or not 0<=age<=.12:
            self.gate_confirmations=0;return False
        distance,bearing=detection['distance'],detection['bearing']
        if not (math.isfinite(distance) and math.isfinite(bearing) and 1.8<distance<4.
                and abs(bearing)<.15 and abs(self.yaw)<.25 and abs(self.roll)<.06 and abs(self.pitch)<.06):
            self.gate_confirmations=0;return False
        c,s=math.cos(self.yaw),math.sin(self.yaw)
        vx,vy=self.integration_velocity[:2]
        dx=.32+distance;dy=distance*math.tan(bearing)
        projected=(self.x-age*(c*vx-s*vy)+c*dx-s*dy,
                   self.y-age*(s*vx+c*vy)+s*dx+c*dy)
        innovation=(10.-projected[0],self.gate_y-projected[1])
        if math.hypot(*innovation)>.6:
            self.gate_confirmations=0;return False
        if self.gate_innovation is None or math.dist(innovation,self.gate_innovation)>.15:self.gate_confirmations=0
        self.gate_innovation=innovation;self.gate_confirmations+=1
        if self.gate_confirmations<3:return False
        self.x+=.2*innovation[0];self.y+=.2*innovation[1]
        self.gate_corrections+=1
        return True

    def pose(self): return (self.x,self.y,self.z,self.yaw)
