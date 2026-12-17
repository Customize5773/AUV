"""Independent ARENA task proof from hull contacts and physics ball positions."""
from sauvc_sim.rules2027 import VERSION
import math
from sauvc_sim.arena import floor_z, PICKUP_X, PICKUP_Z
from sauvc_sim.referee import envelope, wrap
from sauvc_sim.arena_mission import valid_order
from sauvc_sim.arena_layout import layout
from sauvc_sim.arena_scoring import ArenaScore


MISSION_STATUS_FIELDS = (
    'phase', 'reason', 'navigation_passed', 'fallen_flares', 'payload_in_blue',
    'payload_in_pinger', 'payload_acquired', 'payload_grasped', 'reacquisition_crossed',
    'payload_retrieved', 'target_zone_exited', 'passed', 'magnet_attached', 'winch_length',
)


class ArenaJudge:
    def __init__(self, order='B-R-Y', scene_variant=0, blue_drum=1, extended=False, pinger_drum=0,edition='2026',physical=False,prefer_pinger=False):
        self.physical=physical
        self.edition=edition
        self.square_contact=False
        self.square_inside=False
        self.nav_opening_seen=False
        self.order=valid_order(order)
        from sauvc_sim.arena import layout2027
        from sauvc_sim.rules2027 import GATE_U,DRUM_U,DRUM_V,TARGET,SQUARE
        self.gate_x=GATE_U if edition=='2027' else 16.
        self.gate_y=(layout2027(scene_variant) if edition=='2027' else layout(scene_variant))['gate_y']
        self.drum_x=DRUM_U if edition=='2027' else 24.
        self.drum_ys=DRUM_V if edition=='2027' else (12.5,9.5,6.5,3.5)
        self.target_bounds=TARGET
        self.square_center=SQUARE
        if blue_drum not in (1,2,3,4): raise ValueError('invalid blue drum index')
        self.blue_drum=blue_drum-1
        self.prefer_pinger=prefer_pinger
        self.extended=extended
        if pinger_drum==0:pinger_drum=next(i for i in range(1,5) if i!=blue_drum)
        self.score=ArenaScore(self.order,self.blue_drum,pinger_drum-1 if extended or prefer_pinger else None,edition=edition)
        self.payload_acquired=False
        self.payload_grasped=False
        self.payload_retrieved=False
        self.magnet_attached=False;self.winch_length=0.  # sensor kapal: hall magnet + encoder winch
        self.grasp_since=None
        self.gate_side=None
        self.crossing_seen=False
        self.acquisition_since=None
        self.acquisition_candidate=None
        self.phase='START'
        self.reason=''
        self.events=[]
        self.started=None
        self.navigation=False
        self.fallen=[]
        self.contact_times={}
        self.payload_in_blue=False
        self.inside_since=None
        self.surface=False
        self.stopped=False
        self.stop_since=None
        self.previous=None
        self.first_drum=None
        self.ball_initial={}

    def thrust(self,t,active):
        if self.edition=='2027' and active and self.score.started is None:
            self.score.started=t;self.event('THRUST_STARTED',t)

    def event(self,name,t,**extra):
        self.events.append(dict(event=name,time=t,**extra))
        if name=='NAVIGATION_FULL_CROSSING': self.score.award('navigation',t)
        elif name=='START' and self.edition=='2026': self.score.started=t
        elif name=='SURFACE': self.score.finish(t,'surface',square=self.square_inside and not self.square_contact)

    def fail(self,reason,t):
        if self.phase not in ('FAILED','COMPLETE'):
            self.score.finish(t if math.isfinite(t) else (self.score.last_contact_time or 0.),
                              'training_abort:'+reason)
            self.phase,self.reason='FAILED',reason
            self.event('FAILED',t,reason=reason)

    def update(self,pose,t,contacts=(),zero=True):
        if self.phase in ('FAILED','COMPLETE'): return
        if not all(math.isfinite(v) for v in (*pose,t)):
            self.fail('nonfinite_pose',t);return
        lo,hi,yl,yh,zl,zh=envelope(pose)
        kinds=set()
        for contact in contacts:
            if 'navigation_gate' in contact: kinds.add('gate')
            if any(k in contact for k in ('wall_','floor_')): kinds.add('pool')
            if 'drum_' in contact: kinds.add('drum')
        if self.edition=='2027' and any('surfacing_square' in c for c in contacts):self.square_contact=True
        self.score.contacts(t,kinds)
        if self.score.end_reason=='automatic_abort':
            self.fail('automatic_abort',t);return
        if self.started is not None and t-self.started>=900:
            self.score.finish(t,'time_limit');self.fail('time_limit',t);return
        if self.started is None:
            self.started=t
            if not (.3 < pose[0] < 1.1 and 7.6 < pose[1] < 8.4):
                self.fail('invalid_start',t);return
            self.event('START',t)
        if self.previous and math.dist(pose[:3],self.previous[:3])>.5:
            self.fail('pose_discontinuity',t);return
        if self.edition=='2027':
            from sauvc_sim.rules2027 import floor_z as depth
            if lo<-.05 or hi>25.05 or yl<-8.05 or yh>42.05 or zl<max(depth(42-yl),depth(42-yh))-.08:
                self.fail('pool_envelope',t);return
            u,v=self.square_center
            self.square_inside=lo>u-1 and hi<u+1 and yl>v-1 and yh<v+1
            a,b,c,d=self.target_bounds
            outside=hi<a or lo>b or yh<c or yl>d
            if self.score.acquisition is not None and outside and not self.score.retrieval_crossing:
                self.score.award('target_zone_exit',t)
                self.event('TARGET_ZONE_FULL_EXIT',t)
        elif lo<=0 or hi>=25 or yl<=0 or yh>=16 or zl<=max(floor_z(lo),floor_z(hi)):
            self.fail('pool_envelope',t);return
        if self.phase=='START':
            if hi>1.4 and zh>=-.02:
                self.fail('left_start_before_submerged',t);return
            if zh<-.02 and (not self.physical or self.score.started is not None):
                self.phase='RUNNING';self.event('UNDERWATER',t)
        elif zh>=0:
            self.score.finish(t,'surface',square=self.square_inside and not self.square_contact)
            if not (self.navigation and len(self.fallen)==3 and
                    self.drop_task_complete()):
                self.fail('premature_surface',t);return
            if not self.surface:
                self.surface=True;self.event('SURFACE',t)
        for contact in contacts:
            if 'orange_flare' in contact:
                self.fail('orange_flare_contact',t);return
            for label in self.order:
                if label+'::' in contact:
                    if not self.navigation:
                        self.fail('flare_before_navigation',t);return
                    self.contact_times.setdefault(label,t)
            if self.edition=='2026' and any(k in contact for k in ('wall_','floor_','navigation_gate','drum_')):
                self.fail('training_contact:'+contact,t);return
        intersects=lo<=self.gate_x+.025 and hi>=self.gate_x-.025
        if self.edition=='2026':
            if (self.extended or not self.navigation) and lo<=16.025 and hi>=15.975:
                if yl<=self.gate_y-.75 or yh>=self.gate_y+.75 or zl<=floor_z(16) or zh>=floor_z(16)+1:
                    if not self.navigation:
                        self.fail('outside_navigation_opening',t);return
                    self.crossing_seen=False
                else:self.crossing_seen=True
            side=1 if lo>16.025 else -1 if hi<15.975 else None
            if side is not None:
                if self.gate_side is not None and side!=self.gate_side and self.crossing_seen and self.score.acquisition is not None:
                    self.score.award('navigation',t)
                    self.event('REACQUISITION_FULL_CROSSING',t)
                if side!=self.gate_side:self.crossing_seen=False
                self.gate_side=side
            if not self.navigation and lo>16.025:
                if abs(wrap(pose[-1]))>math.pi/3:
                    self.fail('navigation_direction',t);return
                self.navigation=True
                self.event('NAVIGATION_FULL_CROSSING',t)
                self.event('ORDER_ISSUED',t,order=self.order)
        else:
            if intersects and abs(pose[1]-self.gate_y)<.75 and zl>-2.05 and zh<-.45:
                self.nav_opening_seen=True
            if not self.navigation and self.nav_opening_seen and lo>self.gate_x+.025:
                self.navigation=True;self.event('NAVIGATION_FULL_CROSSING',t)
                self.event('ORDER_ISSUED',t,order=self.order)
        if self.surface:
            moved=self.previous is None or math.dist(pose[:3],self.previous[:3])>.001 or abs(wrap(pose[-1]-self.previous[-1]))>.001
            if not zero or moved: self.stop_since=None
            elif self.stop_since is None: self.stop_since=t
            elif t-self.stop_since>=1 and not self.stopped:
                self.stopped=True;self.phase='COMPLETE';self.event('STOPPED',t)
        self.previous=pose

    def physics(self,data):
        if self.phase in ('FAILED','COMPLETE'): return
        t=data['time']
        for label,ball in data['balls'].items():
            pos=ball['position']
            if not all(math.isfinite(v) for v in pos):
                self.fail('nonfinite_ball_pose',t);return
            if not ball['released']:
                self.ball_initial[label]=pos[2]
            if label in self.order and ball['released'] and label not in self.fallen:
                if label in self.ball_initial and pos[2]<self.ball_initial[label]-.12:
                    if not self.navigation or label not in self.contact_times:
                        self.fail('ball_drop_without_legal_contact',t);return
                    self.score.award('flare',t,label=label)
                    if self.edition=='2026' and label != self.order[len(self.fallen)]:
                        self.fail('wrong_flare_order',t);return
                    self.fallen.append(label);self.event('FLARE_BALL_FELL',t,label=label,position=pos)
        ball=data['balls'].get('payload',{})
        if not ball.get('released'): return
        self.score.award('payload',t,ball_id='payload')
        x,y,z=ball['position']
        drum=next((i for i,cy in enumerate(self.drum_ys)
                   if math.hypot(x-self.drum_x,y-cy)<.255 and (-2. if self.edition=='2027' else floor_z(24))+.02<z<(-2. if self.edition=='2027' else floor_z(24))+.16),None)
        if drum != self.acquisition_candidate:
            self.acquisition_candidate=drum;self.acquisition_since=t if drum is not None else None
        if drum is not None and self.acquisition_since is not None and t-self.acquisition_since>.5:
            self.score.award('acquisition',t,ball_id='payload',drum=drum)
            self.payload_acquired=self.score.acquisition is not None
        if self.extended and self.previous is not None:
            pose=self.previous;yaw=pose[-1]
            roll,pitch=pose[3:5] if len(pose)==6 else (0.,0.)
            # The capture tool tilts with the body, including after disarm.
            bx,by,bz=PICKUP_X,-PICKUP_Z*math.sin(roll),PICKUP_Z*math.cos(roll)
            bx,bz=bx*math.cos(pitch)+bz*math.sin(pitch),-bx*math.sin(pitch)+bz*math.cos(pitch)
            point=(pose[0]+bx*math.cos(yaw)-by*math.sin(yaw),
                   pose[1]+bx*math.sin(yaw)+by*math.cos(yaw),pose[2]+bz)
            joint=bool(data.get('payload_attached'))
            contact_grip=data.get('unlatched_bilateral_grip') is True
            near_tool=math.dist((x,y,z),point)<.075
            self.magnet_attached=data.get('magnet_attached') is True
            self.winch_length=float(data.get('winch_length',0.))
            if self.magnet_attached:  # magnet berkabel: alat = ujung kabel, bukan titik gripper tetap
                contact_grip,near_tool=True,math.dist((x,y,z),data.get('magnet_position',(1e9,)*3))<.075
            self.payload_grasped=(joint or contact_grip) and near_tool and self.score.retrieval_crossing
            if self.payload_grasped:
                if self.grasp_since is None:
                    self.grasp_since=t;self.event('PAYLOAD_GRASPED',t,position=[x,y,z])
            else:
                self.grasp_since=None
            # For contact-only grasp, the ball must also clear the drum rim.
            rim_z=(-2. if self.edition=='2027' else floor_z(24))+.32
            retained=(self.grasp_since is not None and t-self.grasp_since>.5
                      and (joint or z-.02>rim_z))
            if retained!=self.payload_retrieved:
                if not retained:
                    self.event('PAYLOAD_RETENTION_LOST',t)
                self.payload_retrieved=retained
                self.score.award('retrieval',t,ball_id='payload',held=retained)
        if drum is not None and self.first_drum is None:
            self.first_drum=drum;self.event('FIRST_PAYLOAD_INSIDE_DRUM',t,drum=drum+1,position=[x,y,z])
        if drum==self.blue_drum and self.first_drum==self.blue_drum and self.navigation and len(self.fallen)==3:
            if self.inside_since is None: self.inside_since=t
            if t-self.inside_since>.5 and not self.payload_in_blue:
                self.payload_in_blue=True;self.event('PAYLOAD_SETTLED_BLUE',t,position=[x,y,z])
        else:
            self.inside_since=None

    def payload_in_pinger(self):
        return self.score.acquisition is not None and self.score.acquisition==self.score.pinger_drum

    def drop_task_complete(self):
        if self.extended:
            return self.payload_acquired and self.payload_retrieved
        return self.payload_in_blue or (self.prefer_pinger and self.payload_in_pinger())

    def result(self):
        return dict(rulebook=VERSION if self.edition=='2027' else '2026 v6.1.0',
                    coordinate_frame='arena_UV' if self.edition=='2027' else 'world',
                    target_zone_exited=self.score.retrieval_crossing if self.edition=='2027' else False,
                    payload_in_pinger=self.payload_in_pinger(),payload_acquired=self.payload_acquired,payload_grasped=self.payload_grasped,
                    payload_retrieved=self.payload_retrieved,magnet_attached=self.magnet_attached,winch_length=self.winch_length,reacquisition_crossed=self.edition=='2026' and self.score.retrieval_crossing,
                    score=self.score.result(),scoring_policy='rulebook_penalties' if self.edition=='2027' else 'strict_training_abort',phase=self.phase,reason=self.reason,navigation_passed=self.navigation,
                    fallen_flares=self.fallen,payload_in_blue=self.payload_in_blue,
                    surface_completed=self.surface,stopped=self.stopped,
                    passed=self.phase!='FAILED' and self.navigation and len(self.fallen)==3
                           and self.drop_task_complete() and self.surface and self.stopped,
                    events=self.events)
