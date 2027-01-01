"""Visual ARENA mission. The target map contains camera estimates, never prop poses."""
import math
import numpy as np
from sauvc_sim.camera_geometry import CameraModel, to_world
from sauvc_sim.geometry import wrap
from sauvc_sim.geometry import floor_z_2026 as floor_z
from sauvc_sim.vehicle_geometry import PICKUP_X, PICKUP_Z, MAGNET_REACH, MAGNET_HOVER, MAGNET_WINCH_Z, MAGNET_SEARCH_Z, MAGNET_CARRY, BODY_BOTTOM_Z
from sauvc_sim.vehicle_geometry import HULL_SIZE, COMPACT_RADIUS, COMPACT_CAMERA_TILT, COMPACT_RIM_CLEARANCE, PICKUP_RIM_CLEARANCE
from sauvc_sim.rules2027 import floor_z as floor2027
from sauvc_sim.onboard_evidence import GateCrossing, outside_target_zone


ANCHOR_RANGE=15.  # m (flare 14,5 m masih jangkar baik di test); jangkar lebih jauh dari ini jaraknya terlalu kasar untuk koreksi posisi

def pose_time(packet):
    stamp=packet.get('stamp',{})
    return stamp.get('sec',0)+stamp.get('nanosec',0)*1e-9


SQUARE_SEARCH=[12.,31.]


def square_near_marker(old, point, pose):
    """Penanda square ada di sisi dekat DAN jauh (2 m). Pengamatan selalu dianggap sisi dekat (+1 m);
    bila target terkunci sisi jauh, pengamatan ~2 m lebih dekat ke kapal adalah yang benar."""
    return 1.5<math.dist(old[:2],point[:2])<2.5 and math.dist(pose[:2],point[:2])<math.dist(pose[:2],old[:2])


def level_rates(roll,pitch):
    return tuple(max(-.4,min(.4,-2*v)) for v in (roll,pitch))


def drum_center(points):
    if len(points)<10:return None
    xy=np.asarray(points)[:,:2]
    mean=xy.mean(axis=0)
    xy=xy-mean
    if np.linalg.svd(xy,compute_uv=False)[-1]<.10:return None
    fit=np.linalg.lstsq(np.column_stack((2*xy,np.ones(len(xy)))),
                        np.sum(xy*xy,axis=1),rcond=None)[0][:2]
    radii=np.linalg.norm(xy-fit,axis=1)
    if abs(radii.mean()-.28)>.018 or np.max(abs(radii-radii.mean()))>.009:return None
    return (fit+mean).tolist()


def pickup_clearance(ball, center, yaw):
    """Conservative circular inner wall, including 5 mm horizontal uncertainty."""
    scale=COMPACT_RADIUS/math.hypot(HULL_SIZE[0]/2,HULL_SIZE[1]/2)
    c,s=math.cos(yaw),math.sin(yaw)
    dx,dy=ball[0]-center[0],ball[1]-center[1]
    radii=[math.hypot(dx+c*x-s*y,dy+s*x+c*y)
           for x in (-HULL_SIZE[0]*scale/2,HULL_SIZE[0]*scale/2)
           for y in (-HULL_SIZE[1]*scale/2,HULL_SIZE[1]*scale/2)]
    return .28-max(radii)-.005


def pickup_heading(ball, center, yaw):
    dx,dy=ball[0]-center[0],ball[1]-center[1]
    if math.hypot(dx,dy)<.012:return yaw
    # Place the long side tangential to the rim; either end may lead.
    tangent=math.atan2(dy,dx)+math.pi/2
    return yaw+min((wrap(tangent-yaw),wrap(tangent+math.pi-yaw)),key=abs)


def valid_order(value):
    parts = value.upper().split('-')
    if len(parts) != 3 or set(parts) != {'B','R','Y'}:
        raise ValueError('flare_order must be a permutation of B-R-Y')
    return [dict(B='blue_flare',R='red_flare',Y='yellow_flare')[p] for p in parts]


class ArenaController:
    def __init__(self, extended=False,edition='2026',physical=False,prefer_pinger=False,compact=False):
        self.compact=compact
        self.physical=physical
        self.cruise_depth=-.3 if physical else -.12
        self.edition=edition
        self.flare_depth=-1.45 if edition=='2027' else -1.
        self.state = 'WAIT'
        self.since = 0.
        self.started = None
        self.reason = ''
        self.history = []
        self.targets = {}
        self.pending = {}
        self.order = None
        self.index = 0
        self.avoid = []
        self.avoided = False
        self.goal = None
        self.origin = None
        self.aligned_since = None
        self.release = False
        self.scan = []
        self.hint_tried = False
        self.prefer_pinger=prefer_pinger  # 23 Des: kapal asli tanpa hydrophone; extended default vision (drum biru)
        self.selected_drum=None
        self.extended=extended
        self.grasp_since=None
        self.grip=False
        self.magnet_on=False;self.winch=0.  # elektromagnet berkabel (ambil ulang bola)
        self.acoustic_target=None
        self.acoustic_time=-math.inf
        self.acoustic_near,self.acoustic_near_time=None,-math.inf  # pinger relatif dari ping dekat (bebas galat estimator)
        self.tilt_since=None
        self.attitude=(0.,0.)
        self.estimated_speed=0.
        self.brake_origin=None
        self.lowering=False
        self.ball_fix_time=-math.inf
        self.visual_drum_center=None
        self.clearance_wait=None
        self.pickup_alignment=None
        self.ball_fix_count=0
        self.ball_fix=None
        self.spiral,self.spiral_t=0.,None
        self.magnet_locked,self.magnet_tries=False,0
        self.acquisition_goal=None
        # Bukti onboard dari pose estimasi; bukan dari referee.
        window=(-2.05,-.45) if edition=='2027' else (floor_z(16.),floor_z(16.)+1.)
        self.navigation_crossing=GateCrossing(window)
        self.reacquisition_crossing=GateCrossing(window)
        self.navigation_passed=False
        self.anchor=False  # True tanpa DVL: koreksi posisi dari landmark
        self.square_log=[]  # diagnosis: pengamatan square mentah
        self.innovation_log=[]  # diagnosis: koreksi jangkar >0,15 m (label, selisih) untuk melacak lompatan kerangka
        self.magnet_log=[]  # diagnosis: penyelarasan magnet tiap 1 s (dx,dy,z-hover,kunci,fix segar)
        self.bearings={}  # label -> (stamp, bearing kamera depan)
        self.reacquisition_crossed=False

    def change(self, state, t, reason=''):
        if self.state != state:
            self.history.append(dict(state=state,time=t,reason=reason))
            self.state,self.since,self.reason = state,t,reason

    def observe(self, packet, pose):
        if not packet.get('fresh') or not packet.get('valid_image'):
            return []
        camera=CameraModel(packet.get('width',640),packet.get('height',480),
                           bottom_tilt=COMPACT_CAMERA_TILT if self.compact else 0.)
        candidates={}
        for obj in packet['detections']:
            if ((self.compact and self.state in ('ALIGN_PICKUP','DESCEND_PICKUP') or self.state in ('MAGNET_ALIGN','MAGNET_LOWER'))
                    and packet.get('camera')=='bottom' and obj['label']=='payload_ball'
                    and obj.get('confirmed')):
                cr,sr=math.cos(self.attitude[0]),math.sin(self.attitude[0])
                cp,sp=math.cos(self.attitude[1]),math.sin(self.attitude[1])
                def level(vec):
                    x,y,z=vec
                    return (cp*x+sp*(sr*y+cr*z),cr*y-sr*z,-sp*x+cp*(sr*y+cr*z))
                def project(pixel,height):
                    ray,origin=camera.ray(pixel,'bottom')
                    origin,ray=level(origin),level(ray)
                    if ray[2]>=-.1:return None
                    distance=(height-pose[2]-origin[2])/ray[2]
                    if distance<=0:return None
                    return to_world([o+distance*r for o,r in zip(origin,ray)],pose)
                point=project(obj['center_px'],-1.96)
                if point and math.dist(point[:2],self.acquisition_goal[:2])<(1.5 if self.state.startswith('MAGNET') else .28):
                    if self.state=='ALIGN_PICKUP':
                        edge=(project(px,-1.98) for px in obj.get('drum_floor_edge_px',[]))
                        self.visual_drum_center=drum_center([p for p in edge if p is not None])
                    stamp=packet['stamp']
                    self.ball_fix_time=stamp['sec']+stamp['nanosec']*1e-9
                    self.ball_fix_count+=1
                    self.ball_fix=point
            if not obj.get('confirmed') or 'position_body_m' not in obj:
                continue
            label = obj['label']
            # Bearing (kolom piksel) tetap sahih dari dekat walau tiang terpotong/jarak <1 m dibuang di bawah;
            # 2 Jan a-flare2: tanpa ini BUMP_FLARE maju buta dan lewat di samping tiang 2,6 cm.
            if label.endswith('_flare') and 'bearing' in obj:self.bearings[label]=(pose_time(packet),obj['bearing'])
            if label=='surfacing_square' and self.edition=='2027' and (self.state not in ('TO_SQUARE','FIND_SQUARE','ALIGN_SQUARE') or abs(math.sin(pose[3]))>.15):continue
            body=obj['position_body_m']
            if label in ('navigation_gate','surfacing_square'):
                if obj.get('span_px',0)<camera.width*.1: continue
                body=camera.gate_position(obj,pose[3],span_m=2. if label=='surfacing_square' else 1.55)
                if body is None: continue
            point = to_world(body,pose)
            if label=='surfacing_square':point[0]+=math.copysign(1.,math.cos(pose[3]))
            if label=='surfacing_square' and len(self.square_log)<400:self.square_log.append(dict(t=pose_time(packet),pose=[round(v,2) for v in pose],body=[round(v,2) for v in body],point=[round(v,2) for v in point[:2]],span=obj.get('span_px'),partial=obj.get('partial')))
            if label.endswith('_flare') and label != 'orange_flare':
                # A 0.8 m pole stands on the configured pool floor. Surface
                # markers and fragmented poles cannot supply its metric height.
                floor=floor2027(42-point[1]) if self.edition=='2027' else floor_z(point[0])
                if abs(point[2]-(floor+.4))>.25:continue
            if label.endswith('_flare') and label != 'orange_flare' and obj['position_body_m'][0] < 1:
                continue
            if not all(math.isfinite(v) for v in point) or not (0<point[0]<25 and (-8<point[1]<42 if self.edition=='2027' else 0<point[1]<16)):
                continue
            candidates.setdefault(label,[]).append((point,obj))
        innovations=[]
        for label,choices in candidates.items():
            old=self.targets.get(label)
            if old is not None:
                point,obj=min(choices,key=lambda row:math.dist(old[:2],row[0][:2]))
                if label=='surfacing_square' and square_near_marker(old,point,pose):
                    self.targets[label]=point;continue
                # Static props cannot jump metres when a thin pole fragments in the image.
                # Square: jarak dari jauh kasar, harus terus diperbaiki saat mendekat -> bukan jangkar.
                anchor=self.anchor and label!='surfacing_square'
                # 2 Jan a-vision-91: orange_flare dari ~19 m (jarak monokular kasar) menggeser kerangka 0,9 m -> bola dicari 54 s.
                if anchor and math.dist(pose[:2],point[:2])>ANCHOR_RANGE:continue
                # Jangkar boleh selisih lebih besar (hanyutan dikoreksi); target biasa tetap ketat.
                if math.dist(old[:2],point[:2])>(1.5 if anchor else .75): continue
                if 'bearing' in obj:self.bearings[label]=(pose_time(packet),obj['bearing'])
                if anchor:
                    # Tanpa DVL: prop statis = jangkar; selisihnya mengoreksi posisi kapal, peta hampir tetap.
                    innovations.append((old[0]-point[0],old[1]-point[1]))
                    if math.dist(old[:2],point[:2])>.15 and len(self.innovation_log)<400:self.innovation_log.append(dict(t=pose_time(packet),state=self.state,label=label,e=[round(old[0]-point[0],2),round(old[1]-point[1],2)]))
                    self.targets[label]=[a*.97+b*.03 for a,b in zip(old,point)]
                else:self.targets[label]=[a*.75+b*.25 for a,b in zip(old,point)]
            else:
                point,_=max(choices,key=lambda row:row[1]['bbox'][3]-row[1]['bbox'][1])
                prior,hits=self.pending.get(label,(point,0))
                if math.dist(prior[:2],point[:2])>.4: hits=0
                filtered=[a*.5+b*.5 for a,b in zip(prior,point)] if hits else point
                self.pending[label]=(filtered,hits+1)
                if hits+1>=3: self.targets[label]=filtered
        return innovations

    def go(self, pose, goal, speed=.65, depth=-1.):
        x,y,z,yaw = pose
        dx,dy = goal[0]-x,goal[1]-y
        distance = math.hypot(dx,dy)
        angle = wrap(math.atan2(dy,dx)-yaw)
        turn = max(-.7,min(.7,angle*1.8)) if distance > .05 else 0.
        forward = min(speed,distance*.8) if abs(angle) < .25 else 0.
        return forward,0.,max(-.3,min(.3,(depth-z)*1.5)),turn

    def magnet_mode(self):
        """Badan standar, gripper tetap tak menjangkau dasar drum -> ambil ulang dengan elektromagnet berkabel."""
        return self.extended and not self.compact and PICKUP_RIM_CLEARANCE<0

    def pickup_reachable(self):
        if self.compact:return COMPACT_RIM_CLEARANCE>=0
        return PICKUP_RIM_CLEARANCE>=0 or MAGNET_REACH>=0

    def magnet_pickup(self,pose,t,sensed,zero):
        x,y,z,yaw=pose
        # ponytail: tepat di atas bola, bayangan kapal menutup bola (18 Des: fix hilang saat sudah di atasnya);
        # fix ≤10 s dipakai karena kerangka tak drift tanpa landmark (DRIFT_HOLD). Turunkan bila kerangka drift lagi.
        fresh=self.ball_fix is not None and t-self.ball_fix_time<10.
        hover=-2.+.32+MAGNET_HOVER-BODY_BOTTOM_Z  # titik terendah badan MAGNET_HOVER di atas bibir drum
        if self.ball_fix is not None:goal=self.ball_fix[:2]
        else:
            # Tanpa DVL estimasi drum bisa meleset ~1 m: cari bola dari tinggi (kamera bawah ±0,5 m) dengan spiral.
            self.spiral+=max(0.,t-(self.spiral_t if self.spiral_t is not None else t))*.1/max(.3*self.spiral/6.283,.2)
            self.spiral_t=t
            r=min(1.2,.3*self.spiral/6.283)
            goal=(self.acquisition_goal[0]+r*math.cos(self.spiral),self.acquisition_goal[1]+r*math.sin(self.spiral))
        dx,dy=goal[0]-x,goal[1]-y
        if len(self.magnet_log)<600 and (not self.magnet_log or t-self.magnet_log[-1]['t']>=1.):
            self.magnet_log.append(dict(t=round(t,1),state=self.state,dx=round(dx,3),dy=round(dy,3),dz=round(z-(hover if self.magnet_locked or self.state!='MAGNET_ALIGN' else MAGNET_SEARCH_Z),3),
                                        locked=self.magnet_locked,fresh=fresh,fix=self.ball_fix is not None))
        if self.state=='MAGNET_ALIGN':
            # Kunci: sekali turun karena fix valid, tetap di hover walau fix menua (tepat di atas bola, kamera tak melihatnya;
            # 19 Des: kapal 3 cm di atas bola naik lagi saat fix > 10 s). Lepas kunci hanya bila fix baru jauh (> 0,3 m).
            if fresh and math.hypot(dx,dy)<.1:self.magnet_locked=True
            elif math.hypot(dx,dy)>.3:self.magnet_locked=False
            if not self.magnet_locked:hover=MAGNET_SEARCH_Z
            if self.magnet_locked and math.hypot(dx,dy)<.03 and abs(z-hover)<.03:
                if self.aligned_since is None:self.aligned_since=t
                if t-self.aligned_since>1.:
                    self.magnet_on=True;self.change('MAGNET_LOWER',t)
            else:self.aligned_since=None
            if t-self.since>150:
                self.change('ABORT',t,'magnet_align_timeout');return zero
        elif self.state=='MAGNET_LOWER':
            # Ujung magnet ke puncak bola di dasar drum (+1 cm tekan); panjang dari kedalaman hull saat ini.
            self.winch=max(0.,z+MAGNET_WINCH_Z-(-2.+.06))+.01
            if sensed.get('magnet_attached'):self.change('MAGNET_RAISE',t)
            elif t-self.since>12:
                # Bola bisa menggelinding di dasar drum (19 Des sim: 3,5 mm/s) setelah fix terakhir: ukur ulang dari tinggi.
                self.magnet_tries+=1
                if self.magnet_tries>=3:
                    self.change('ABORT',t,'magnet_no_capture');return zero
                # Buang fix lama + ulang spiral: tepat di atas bola kamera tak melihatnya (bayangan kapal), jadi diam di fix lama
                # menunggu fix baru = deadlock (19 Des rep4: 3 mm di atas bola, magnet tak nyala 145 s).
                self.magnet_on,self.winch,self.magnet_locked,self.ball_fix_time=False,0.,False,-math.inf
                self.ball_fix,self.spiral,self.spiral_t=None,0.,None
                self.aligned_since=None;self.change('MAGNET_ALIGN',t,'magnet_retry')
        elif self.state=='MAGNET_RAISE':
            self.winch=MAGNET_CARRY
            if not sensed.get('magnet_attached'):
                self.change('ABORT',t,'magnet_lost');return zero
            if float(sensed.get('winch_length',1.))<MAGNET_CARRY+.02:
                self.change('TO_SQUARE' if self.edition=='2027' else 'SURFACE',t);return zero
            if t-self.since>15:
                self.change('ABORT',t,'magnet_raise_timeout');return zero
        c,sn=math.cos(yaw),math.sin(yaw)
        # ponytail: gain lebih tinggi dekat target; 0,8 x 4 cm terlalu kecil untuk thruster (19 Des: mandek 4 cm). PID bila berosilasi.
        k=2. if math.hypot(dx,dy)<.2 else .8
        return (max(-.12,min(.12,(dx*c+dy*sn)*k)),max(-.12,min(.12,(-dx*sn+dy*c)*k)),
                max(-.12,min(.12,(hover-z)*1.5)),0.)

    def command(self, pose, t, sensed):
        """sensed: hanya field SIM_ORACLE_FIELDS (onboard_evidence). Sisanya dihitung dari pose."""
        zero = (0.,0.,0.,0.)
        if self.state in ('ABORT','DONE'):
            return zero
        if not all(math.isfinite(v) for v in (*pose,t)):
            self.change('ABORT',t,'nonfinite_pose')
            return zero
        body=(*pose[:3],*self.attitude,pose[-1])
        if not self.navigation_passed and self.navigation_crossing.update(body,self.targets.get('navigation_gate')):
            self.navigation_passed=True
        if self.started is None:
            if self.extended and not self.pickup_reachable():
                self.change('ABORT',t,'fixed_gripper_unreachable' if self.compact else 'magnet_unreachable');return zero
            self.started=t
            self.change('DIVE',t)
        if t-self.started > 850 or (t-self.since > 150 and self.state not in ('SCAN_DRUMS',)):
            self.change('ABORT',t,'mission_or_state_timeout')
            return zero
        x,y,z,yaw = pose
        nav_depth=-1. if self.edition=='2027' else (-.65 if x<3 or x>22 else -.8)
        if self.state == 'DIVE':
            if z < nav_depth+.06:
                self.change('NAVIGATE',t)
            return 0.,0.,max(-.3,min(.3,(nav_depth-z)*1.8)),0.
        if self.state == 'NAVIGATE':
            if self.navigation_passed:
                if self.edition=='2027':
                    self.change('WAIT_ORDER',t);return zero
                gate=self.targets.get('navigation_gate')
                self.goal=[x+1.2,y] if gate is None else [gate[0]+1.6,gate[1]]
                self.change('CLEAR_GATE',t)
                return zero
            orange=self.targets.get('orange_flare')
            if orange and not self.avoided and not self.avoid:
                self.avoid=[[orange[0]-1.3,orange[1]-1.3],[orange[0]+1.5,orange[1]-1.3]]
            if self.avoid:
                if math.dist(pose[:2],self.avoid[0]) < .15:
                    self.avoid.pop(0)
                    if not self.avoid: self.avoided=True
                else:
                    return self.go(pose,self.avoid[0],depth=nav_depth)
            gate=self.targets.get('navigation_gate')
            if gate:
                depth=nav_depth if self.extended else max(-1.15,min(-.85,gate[2]))
                return self.go(pose,[gate[0]+1.2,gate[1]],.45,depth)
            if x > 21:
                self.change('ABORT',t,'gate_not_found')
                return zero
            return self.go(pose,[x+2,8.],.45,depth=nav_depth)
        if self.state == 'CLEAR_GATE':
            if math.dist(pose[:2],self.goal) < .15:
                gate=self.targets['navigation_gate']
                self.goal=[gate[0]-1.4,gate[1]]
                self.change('RETURN_GATE',t)
            return self.go(pose,self.goal,.4,depth=nav_depth)
        if self.state == 'RETURN_GATE':
            if math.dist(pose[:2],self.goal) < .15:
                self.change('WAIT_ORDER',t)
                return zero
            return self.go(pose,self.goal,.4,depth=nav_depth)
        if self.state == 'WAIT_ORDER':
            if self.order is not None:
                self.change('FIND_FLARE',t)
            return zero
        if self.state == 'FIND_FLARE':
            label=self.order[self.index]
            if label in self.targets:
                self.goal=list(self.targets[label])
                self.change('APPROACH_FLARE',t)
                return zero
            if self.edition=='2027' and math.dist(pose[:2],(16.5,16.))>.2:
                return self.go(pose,(16.5,16.),.55,depth=self.flare_depth)
            return 0.,0.,max(-.2,min(.2,(self.flare_depth-z)*1.5)),.35
        if self.state == 'APPROACH_FLARE':
            label=self.order[self.index]
            if label in self.targets:
                self.goal=list(self.targets[label])
            if math.dist(pose[:2],self.goal[:2]) < .65:
                self.change('BUMP_FLARE',t)
            return self.go(pose,self.goal,.45,depth=self.flare_depth)
        if self.state == 'BUMP_FLARE':
            label=self.order[self.index]
            if label in sensed.get('fallen_flares',[]):
                self.origin=pose[:2]
                self.change('BACK_OFF',t)
                return zero
            if t-self.since > 8:
                self.change('ABORT',t,'flare_contact_did_not_drop_ball')
                return zero
            seen=self.bearings.get(label)
            # Tiang 2,6 cm (dulu 1,6): arahkan haluan ke bearing kamera terbaru, jangan maju buta.
            turn=max(-.3,min(.3,1.5*seen[1])) if seen and t-seen[0]<.5 else 0.
            return .18,0.,max(-.2,min(.2,(self.flare_depth-z)*1.5)),turn
        if self.state == 'BACK_OFF':
            if math.dist(pose[:2],self.origin) > .75:
                self.index+=1
                if self.index == 3:
                    self.goal=[22.,12.] if self.edition=='2027' else [22.5,.4]
                    self.change('TO_TARGET_ZONE',t)
                else:
                    self.change('FIND_FLARE',t)
                return zero
            return -.3,0.,0.,0.
        if self.state == 'TO_TARGET_ZONE':
            if math.dist(pose[:2],self.goal) < .15:
                self.scan=[]
                for i,scan_x in enumerate((22.,21.7,22.3,21.4,22.6) if self.edition=='2027' else (24.,23.7,24.3,23.4,24.6)):
                    lo,hi=(12.,24.) if self.edition=='2027' else (.4,15.6)
                    ys=(lo,hi) if i%2==0 else (hi,lo)
                    self.scan.extend([[scan_x,scan_y] for scan_y in ys])
                self.goal=self.scan.pop(0)
                self.change('SCAN_DRUMS',t)
            return self.go(pose,self.goal,.7,depth=self.cruise_depth)
        if self.state == 'SCAN_DRUMS':
            if self.prefer_pinger and self.acoustic_target is not None and t-self.acoustic_time<=.5:
                self.scan_resume_goal=self.goal
                self.selected_drum='pinger'
                self.goal=[*self.acoustic_target, self.cruise_depth]
                self.change('ALIGN_DRUM',t)
                return zero
            if not (self.extended and self.prefer_pinger) and 'blue_drum' in self.targets:
                self.selected_drum='blue'
                self.goal=list(self.targets['blue_drum'])
                self.change('ALIGN_DRUM',t)
                return zero
            hint=self.targets.get('blue_drum_hint')
            if hint is not None and not self.hint_tried:
                # Kamera depan melihat drum biru: datangi dulu, kamera bawah yang memastikan.
                self.hint_tried,self.scan_resume_goal=True,self.goal
                self.history.append(dict(state='SCAN_DRUMS',time=t,reason='front_blue_drum_hint'))
            if self.hint_tried and self.scan_resume_goal is not None:
                self.goal=list(hint[:2])
                if math.dist(pose[:2],self.goal) < .08:
                    self.goal,self.scan_resume_goal=self.scan_resume_goal,None  # salah petunjuk: lanjut scan
                return self.go(pose,self.goal,.15,depth=self.cruise_depth)
            if math.dist(pose[:2],self.goal) < .08:
                if not self.scan:
                    self.change('ABORT',t,'blue_drum_not_found')
                    return zero
                self.goal=self.scan.pop(0)
            return self.go(pose,self.goal,.15,depth=self.cruise_depth)
        if self.state == 'ALIGN_DRUM':
            if self.selected_drum=='pinger':
                if not self.extended and t-self.acoustic_time>.5:
                    self.prefer_pinger=False
                    self.selected_drum=None
                    self.aligned_since=None
                    self.goal=self.scan_resume_goal
                    self.change('SCAN_DRUMS',t,'pinger_stale_use_blue');return zero
                if t-self.acoustic_time>.5:
                    self.change('ABORT',t,'stale_acoustics');return zero
                # 22 Des: target triangulasi ikut galat estimator (0,35 m) → bola jatuh 0,38 m dari pusat, di luar drum.
                near=self.acoustic_near is not None and t-self.acoustic_near_time<=.5
                self.goal=[*(self.acoustic_near if near else self.acoustic_target),self.cruise_depth]
            else:self.goal=list(self.targets.get('blue_drum',self.goal))
            # Both loading and pickup use the centered gripper.
            dx,dy=self.goal[0]-(x+PICKUP_X*math.cos(yaw)),self.goal[1]-(y+PICKUP_X*math.sin(yaw))
            drop_depth=self.cruise_depth
            if self.compact:
                if math.hypot(dx,dy)<.035 or self.lowering:
                    self.lowering=True
                    drop_depth=-2.+.11-PICKUP_Z
            if math.hypot(dx,dy) < (.015 if self.compact else .025) and (
                    not self.compact or (abs(z-drop_depth)<.010 and self.estimated_speed<.015)):
                if self.aligned_since is None: self.aligned_since=t
                if t-self.aligned_since > 1:
                    self.acquisition_goal=list(self.goal)
                    if self.compact:
                        self.brake_origin=pose[:2]
                        self.aligned_since=t
                        self.change('BRAKE_RELEASE',t)
                        return zero
                    self.release=True
                    self.change('WAIT_PAYLOAD',t)
                    return zero
                if not self.compact:return zero
            else:self.aligned_since=None
            vz=(drop_depth-z)*1.5
            if self.compact and z< -1.42:vz=max(-.045,vz)
            vx,vy=dx*.8,dy*.8
            return (max(-.2,min(.2,vx*math.cos(yaw)+vy*math.sin(yaw))),
                    max(-.2,min(.2,-vx*math.sin(yaw)+vy*math.cos(yaw))),
                    max(-.2,min(.2,vz)),0.)
        if self.state=='BRAKE_RELEASE':
            if math.dist(self.acquisition_goal[:2],pose[:2])>.025 or abs(z-(-2.+.11-PICKUP_Z))>.025:
                self.aligned_since=None
                self.change('ALIGN_DRUM',t)
            elif t-self.since>12:
                self.change('ABORT',t,'release_motion_not_settled')
            elif t-self.aligned_since>=2.:
                # Bound lateral drift across a window, instead of one noisy DVL sample.
                if math.dist(self.brake_origin,pose[:2])<=.003 and self.estimated_speed<.015:
                    self.release=True
                    self.change('WAIT_PAYLOAD',t)
                self.brake_origin=pose[:2]
                self.aligned_since=t
            return zero
        if self.state == 'WAIT_PAYLOAD':
            if sensed.get('payload_acquired' if self.extended else ('payload_in_pinger' if self.selected_drum=='pinger' else 'payload_in_blue')):
                if self.extended:
                    if self.edition=='2027':
                        if self.compact:
                            self.change('CLEAR_DRUM',t);return zero
                        self.goal=[20.3,self.acquisition_goal[1]]
                        self.change('EXIT_TARGET_ZONE',t);return zero
                    gate=self.targets['navigation_gate']
                    self.goal=[gate[0]+1.6,gate[1]]
                    self.change('TO_REACQUISITION_GATE',t)
                else:self.change('TO_SQUARE',t) if self.edition=='2027' else self.change('SURFACE',t)
            elif t-self.since > 8:
                self.change('ABORT',t,'payload_not_inside_selected_drum')
            return zero
        if self.state=='CLEAR_DRUM':
            if z< -1.2:
                return 0.,0.,.10,0.
            self.goal=[20.3,self.acquisition_goal[1]]
            self.change('EXIT_TARGET_ZONE',t)
            return zero
        if self.state=='EXIT_TARGET_ZONE':
            if outside_target_zone(body):
                self.goal=list(self.acquisition_goal);self.change('TO_PICKUP',t)
            return self.go(pose,self.goal,.5,depth=-.9)
        if self.state=='TO_SQUARE':
            # Titik cari di samping kualifikasi (bukan pose square). ponytail: u=12 (dulu 11) memberi ±3 m ke penanda dekat;
            # 20 Des tanpa DVL: posisi meleset 1,2 m → penanda dekat cuma 1,8 m (tak terdeteksi), terkunci penanda jauh, surface 2 m di luar.
            if self.goal!=SQUARE_SEARCH:self.goal=list(SQUARE_SEARCH)
            if math.dist(pose[:2],self.goal)<.12:self.change('FIND_SQUARE',t)
            return self.go(pose,self.goal,.75,depth=-.6)
        if self.state=='FIND_SQUARE':
            if 'surfacing_square' in self.targets:
                self.goal=list(self.targets['surfacing_square']);self.aligned_since=None
                self.change('ALIGN_SQUARE',t);return zero
            return 0.,0.,max(-.15,min(.15,(-.6-z)*1.5)),.3
        if self.state=='ALIGN_SQUARE':
            self.goal=list(self.targets.get('surfacing_square',self.goal))
            # Square ±1 m: 15 cm cukup (20 Des: kapal mandek tepat 5 cm dari target 150 s → timeout, padahal di pusat square).
            if math.dist(pose[:2],self.goal[:2])<.15:
                if self.aligned_since is None:self.aligned_since=t
                if t-self.aligned_since>1:self.change('SURFACE',t)
                return zero
            self.aligned_since=None
            return self.go(pose,self.goal,.35,depth=-.6)
        if self.state in ('TO_REACQUISITION_GATE','REACQUISITION_CROSS','REACQUISITION_EXIT'):
            if self.state=='REACQUISITION_CROSS' and self.reacquisition_crossing.update(body,self.targets['navigation_gate'],forward=False):
                self.reacquisition_crossed=True
            if math.dist(pose[:2],self.goal)<.1:
                gate=self.targets['navigation_gate']
                if self.state=='TO_REACQUISITION_GATE':
                    self.goal=[gate[0]-1.6,gate[1]];self.change('REACQUISITION_CROSS',t)
                elif self.state=='REACQUISITION_CROSS':
                    if not self.reacquisition_crossed:
                        self.change('ABORT',t,'missing_reacquisition_crossing');return zero
                    self.goal=[gate[0]+1.6,gate[1]];self.change('REACQUISITION_EXIT',t)
                else:
                    self.goal=list(self.acquisition_goal);self.change('TO_PICKUP',t)
            return self.go(pose,self.goal,.65,depth=nav_depth)
        if self.state=='TO_PICKUP':
            if math.dist(pose[:2],self.goal[:2])<.4:
                self.aligned_since=None;self.change('MAGNET_ALIGN' if self.magnet_mode() else 'ALIGN_PICKUP',t)
            return self.go(pose,self.goal,.65,depth=self.cruise_depth)
        if self.state in ('MAGNET_ALIGN','MAGNET_LOWER','MAGNET_RAISE'):
            return self.magnet_pickup(pose,t,sensed,zero)
        if self.state in ('ALIGN_PICKUP','DESCEND_PICKUP','LIFT_PICKUP'):
            if not self.pickup_reachable() or self.magnet_mode():
                self.change('ABORT',t,'fixed_gripper_unreachable');return zero
            dx,dy=self.goal[0]-(x+PICKUP_X*math.cos(yaw)),self.goal[1]-(y+PICKUP_X*math.sin(yaw))
            if self.compact and self.state!='LIFT_PICKUP':
                tracking = self.ball_fix is not None or self.state=='DESCEND_PICKUP'
                if tracking and not self.grip and t-self.ball_fix_time>.5:
                    if t-self.ball_fix_time>3.:
                        self.change('ABORT',t,'pickup_ball_track_lost')
                    return zero
                if self.ball_fix is None:
                    survey=-2.+.39-PICKUP_Z
                    if t-self.since>40:
                        self.change('ABORT',t,'pickup_ball_not_visible');return zero
                    # Stay above the rim while searching from the acquisition location.
                    return (max(-.1,min(.1,(dx*math.cos(yaw)+dy*math.sin(yaw)))),
                            max(-.1,min(.1,(-dx*math.sin(yaw)+dy*math.cos(yaw)))),
                            max(-.10,min(.10,survey-z)),0.)
                self.goal=list(self.ball_fix)
                dx,dy=self.goal[0]-x,self.goal[1]-y
            pickup_depth=-2.+.08-PICKUP_Z if self.compact else None
            if self.compact and self.ball_fix is not None:
                roll,pitch=self.attitude
                lever_x=PICKUP_Z*math.sin(pitch)*math.cos(roll)
                lever_y=-PICKUP_Z*math.sin(roll)
                dx-=lever_x*math.cos(yaw)-lever_y*math.sin(yaw)
                dy-=lever_x*math.sin(yaw)+lever_y*math.cos(yaw)
                pickup_depth=-2.+.08-PICKUP_Z*math.cos(pitch)*math.cos(roll)
            yaw_error=0.
            if self.compact and self.state=='ALIGN_PICKUP' and self.ball_fix is not None:
                if self.pickup_alignment is None and abs(z-(-2.+.39-PICKUP_Z))<.04 and t-self.ball_fix_time<.3:
                    center=self.acoustic_target if self.acoustic_target is not None and t-self.acoustic_time<.5 else self.acquisition_goal
                    source='acoustic'
                    if (self.visual_drum_center is not None and
                            math.dist(self.ball_fix[:2],self.visual_drum_center)<.26):
                        center=self.visual_drum_center
                        source='bottom_camera'
                    heading=pickup_heading(self.ball_fix,center,yaw)
                    self.pickup_alignment=dict(time=t,heading=heading,center=center[:2],ball=self.ball_fix[:2],source=source)
            if self.compact and self.pickup_alignment is not None:
                yaw_error=wrap(self.pickup_alignment['heading']-yaw)
            if (self.state=='ALIGN_PICKUP' and math.hypot(dx,dy)<.012 and
                    (not self.compact or (abs(z-(-2.+.39-PICKUP_Z))<.012 and t-self.ball_fix_time<.3
                                          and self.pickup_alignment is not None and abs(yaw_error)<.035))):
                center=self.visual_drum_center
                clearance=pickup_clearance(self.ball_fix,center,yaw) if center is not None else -math.inf
                if clearance<=0:
                    if self.clearance_wait is None:self.clearance_wait=t
                    if t-self.clearance_wait>3:
                        self.change('ABORT',t,'pickup_clearance_unverified')
                    return zero
                self.clearance_wait=None
                self.change('DESCEND_PICKUP',t)
            if self.state=='DESCEND_PICKUP':
                if self.compact:
                    if abs(z-pickup_depth)<.002 and math.hypot(dx,dy)<.003:
                        if self.aligned_since is None:self.aligned_since=t
                        if t-self.aligned_since>.4:self.grip=True
                    else:self.aligned_since=None
                else:self.grip=True
                if sensed.get('payload_grasped'):
                    if self.grasp_since is None:self.grasp_since=t
                    if not self.compact or t-self.grasp_since>=2.:
                        self.change('LIFT_PICKUP',t)
                    else:return zero
                elif t-self.since>(45 if self.compact else 15):
                    self.change('ABORT',t,'pickup_not_proven');return zero
                else:self.grasp_since=None
            if self.compact and self.state=='LIFT_PICKUP' and not sensed.get('payload_grasped'):
                self.change('ABORT',t,'pickup_lost_during_lift');return zero
            if self.state=='LIFT_PICKUP' and z>(self.cruise_depth-.06 if self.physical else -.3):
                if self.compact and not sensed.get('payload_retrieved'):
                    self.change('ABORT',t,'pickup_lift_unverified');return zero
                self.change('TO_SQUARE' if self.edition=='2027' else 'SURFACE',t);return zero
            # A 2 mm contact approach makes the roof touch the ball before settling.
            depth=self.cruise_depth if self.state in ('ALIGN_PICKUP','LIFT_PICKUP') else (-2. if self.edition=='2027' else floor_z(self.goal[0]))-PICKUP_Z+(.08 if self.compact else .038)
            if self.compact and self.state=='DESCEND_PICKUP':depth=pickup_depth
            if self.compact and self.state=='ALIGN_PICKUP':
                depth=-2.+.39-PICKUP_Z
            vz=max(-.12,min(.12,(depth-z)*1.5))
            if self.compact and self.state=='LIFT_PICKUP':
                vz=min(.08,vz)
            if self.compact and self.state=='DESCEND_PICKUP':
                if z-depth<.24:
                    vz=max(-.04,vz)
                if max(map(abs,self.attitude))>math.radians(8):
                    if self.tilt_since is None:self.tilt_since=t
                    if t-self.tilt_since>.5:
                        self.change('ABORT',t,'pickup_excess_tilt');return zero
                    vz=0.
                else:self.tilt_since=None
                if math.hypot(dx,dy)>.015:vz=max(0.,vz)
            return (max(-.12,min(.12,(dx*math.cos(yaw)+dy*math.sin(yaw))*.8)),
                    max(-.12,min(.12,(-dx*math.sin(yaw)+dy*math.cos(yaw))*.8)),
                    vz,max(-.4,min(.4,yaw_error)))
        if self.state == 'SURFACE':
            if z >= -.055:
                self.change('STOP',t)
                return zero
            return 0.,0.,min(.25,max(.035,(-.05-z)*1.5)),0.
        # Onboard: diam di permukaan 1 s dianggap selesai (referee memakai syarat yang sama).
        if self.state == 'STOP' and t-self.since>=1.:
            self.change('DONE',t)
        return zero
