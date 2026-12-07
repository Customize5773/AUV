"""Feedback controller; the visual mode estimates gate position only from images."""
import math
from auv_autonomy.geometry import wrap

MAX_SPEED_SCALE = 8.0


def clamp(value, limit):
    return max(-limit, min(limit, value))


class QualificationController:
    def __init__(self, mode='vision', lane=1, speed_scale=MAX_SPEED_SCALE, physical=False,edition='2026'):
        if mode not in ('vision', 'odom'):
            raise ValueError('unknown navigation mode')
        if physical and mode!='vision':raise ValueError('dynamic qualification requires visual navigation')
        if not math.isfinite(speed_scale) or not 0 < speed_scale <= MAX_SPEED_SCALE:
            raise ValueError('speed_scale must be finite and in (0, 8]')
        self.speed_scale = speed_scale
        self.physical = physical
        self.edition=edition
        self.turn_clearance = 0.6 if physical else 1.8
        self.mode = mode
        self.state = 'WAIT_READY'
        self.reason = ''
        self.since = 0
        self.started = None
        self.gate = None
        self.target = None
        from auv_autonomy.rules2027 import LANES
        self.lane_y = LANES[lane-1] if edition=='2027' else (4 if lane == 1 else 12)
        self.turn_start = None
        self.turn_progress = 0
        self.last_yaw = None
        self.lost_since = None
        self.history = []

    def change(self, state, t, reason=''):
        self.state, self.since, self.reason = state, t, reason
        self.history.append({'state': state, 'time': t, 'reason': reason})

    def command(self, pose, t, detection, detection_age, sensed):
        """sensed: kosong di mode dinamis (kapal). Hanya mode kinematik latihan (physical=False)
        memakai oracle simulator `qualification_passed` dan `events`."""
        x, y, z, yaw = pose
        if self.state in ('DONE', 'ABORT'):
            return (0., 0., 0., 0.)
        if self.started is None:
            self.started = t
            self.change('DIVE', t)
        if t-self.started > 180:
            self.change('ABORT', t, 'mission_timeout')
            return (0., 0., 0., 0.)
        vx = vy = yaw_rate = 0.
        depth = -.5 if self.edition=='2027' else -.6
        vz = clamp((depth-z)*1.5, .2)
        if self.physical:vz/=self.speed_scale
        if self.state == 'DIVE':
            # Approach once submerged; keep regulating depth during the transit.
            if abs(z-depth) < .025 or (self.physical and self.edition=='2027' and z<=-.25):
                self.change('FIND_GATE', t)
        elif self.state == 'TURN':
            if self.last_yaw is not None:
                self.turn_progress += wrap(yaw-self.last_yaw)
            self.last_yaw = yaw
            remaining = -math.pi-self.turn_progress
            yaw_rate = clamp(remaining*1.8, .7 if self.physical else .5)
            if self.physical:yaw_rate/=self.speed_scale
            if abs(remaining) < .025:
                self.target = None
                self.change('FIND_RETURN_GATE', t)
        elif self.state == 'CLEAR_GATE':
            vx = .3
            # Leave enough stand-off for both posts to fit the front camera after turning.
            if math.dist((x, y), self.turn_start) > self.turn_clearance:
                if self.physical:vx=0.
                self.last_yaw = yaw
                self.turn_progress = 0
                self.change('TURN', t)
        elif self.state in ('SURFACE', 'STOP'):
            if self.state=='STOP':
                # Onboard: diam 1 s di permukaan dianggap selesai (referee memakai syarat yang sama).
                if t-self.since>=1.:self.change('DONE',t)
                return (0.,0.,0.,0.)
            vz = clamp((-.05-z)*1.5, .2)
            if self.physical:vz/=self.speed_scale
            if z >= -.06:
                vz = 0.
                if self.state == 'SURFACE':
                    self.change('STOP', t)
        else:
            returning = self.state in ('FIND_RETURN_GATE', 'ALIGN_RETURN', 'PASS_BACK')
            if not self.physical and sensed.get('qualification_passed'):
                self.change('SURFACE', t)
                return (0., 0., self.speed_scale*clamp((-.05-z)*1.5, .2),0.)
            if not self.physical and not returning and any(e['event'] == 'FULL_OUTBOUND' for e in sensed.get('events', [])):
                self.turn_start = (x, y)
                self.change('CLEAR_GATE', t)
                return (0., 0., vz, 0.)
            if self.mode == 'odom':
                dx, dy = 10-x, self.lane_y-y
                bearing = wrap(math.atan2(dy, dx)-yaw)
                distance = math.hypot(dx, dy)
                seen = True
            else:
                seen = detection is not None and detection_age < .6
                # A recently received pre-turn image still describes the old heading.
                if seen and self.physical and self.edition=='2027' and self.state=='FIND_RETURN_GATE':
                    seen = detection.get('stamp',t) >= self.since
                bearing = detection['bearing'] if seen else 0.
                distance = detection['distance'] if seen else math.inf
            if returning and self.edition=='2027' and self.gate is not None and seen:
                predicted=(x+.32*math.cos(yaw)+distance*math.cos(yaw+bearing),
                           y+.32*math.sin(yaw)+distance*math.sin(yaw+bearing))
                if math.dist(predicted,self.gate)>1.5:seen=False
            passing = self.state in ('PASS_OUT', 'PASS_BACK')
            if passing:
                # Hold the last visual heading through the near-field blind zone.
                dx, dy = self.target[0]-x, self.target[1]-y
                along = dx*math.cos(self.target[2]) + dy*math.sin(self.target[2])
                if self.physical and along<-.6:
                    if returning:self.change('SURFACE',t)
                    else:
                        self.turn_start=(x,y);self.change('CLEAR_GATE',t)
                    return (0.,0.,vz*self.speed_scale,0.)
                gain=1 if self.physical else min(self.speed_scale,2)
                yaw_rate = clamp(wrap(self.target[2]-yaw)*2, .4)*gain/self.speed_scale
                vx = .25
                if along < -.65:
                    self.change('ABORT', t, 'crossing_not_confirmed')
                    vx = yaw_rate = 0.
            elif seen:
                self.lost_since = None
                # Camera updates at 10 Hz: increasing this gain with thrust causes oscillation.
                gain=1 if self.physical else min(self.speed_scale,2)
                yaw_rate = clamp(1.6*bearing, .4)*gain/self.speed_scale
                if self.state.startswith('FIND'):
                    self.change('ALIGN_RETURN' if returning else 'ALIGN', t)
                vx = .3 if abs(bearing) < .12 else .08
                if distance < 2.5 and abs(bearing) >= .035:
                    vx = 0.
                if abs(bearing) < .035 and distance < 1.8:
                    angle = yaw+bearing
                    # Camera is 0.32 m in front of the odometry origin.
                    offset = .32 if self.mode == 'vision' else 0.
                    self.target = (x + offset*math.cos(yaw) + distance*math.cos(angle),
                                   y + offset*math.sin(yaw) + distance*math.sin(angle), angle)
                    if not returning:self.gate=self.target[:2]
                    self.change('PASS_BACK' if returning else 'PASS_OUT', t)
            else:
                if self.lost_since is None:
                    self.lost_since = t
                if t-self.lost_since > 8:
                    self.change('ABORT', t, 'gate_lost')
                else:
                    if returning and self.edition=='2027' and self.gate is not None:
                        angle=math.atan2(self.gate[1]-y,self.gate[0]-x)
                        yaw_rate=clamp(wrap(angle-yaw)*1.6,.3)/self.speed_scale
                        if math.dist((x,y),self.gate)<2.1:vx=-.15/self.speed_scale
                    else:
                        yaw_rate = .18*math.cos((t-self.lost_since)*.7)
                        if self.physical:yaw_rate/=self.speed_scale
        if self.state == 'ABORT':
            return (0., 0., 0., 0.)
        command=tuple(self.speed_scale*v for v in (vx, vy, vz, yaw_rate))
        return tuple(clamp(v,limit) for v,limit in zip(command,(.9,.6,.3,.7))) if self.physical else command
