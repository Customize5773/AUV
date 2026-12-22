"""Four-hydrophone far-field bearing and planar triangulation; no source coordinates."""
import math


class AcousticTracker:
    def __init__(self,bounds=(0.,25.,0.,16.)):
        self.bounds=bounds
        self.rays=[]
        self.target=None
        self.last=None

    def update(self,packet,pose):
        if not isinstance(packet,dict):return None
        t=packet.get('time');delays=packet.get('tdoa_s',[])
        if not isinstance(delays,list) or len(delays)!=4 or len(pose)!=4:return None
        if not all(isinstance(v,(int,float)) and math.isfinite(v) for v in [*delays,*pose,t]):return None
        if packet.get('frequency_hz')!=45000 or max(abs(v) for v in delays)>.0002:return None
        if self.last is not None and t<=self.last:return None
        self.last=t
        dx=(delays[1]-delays[0])*1500/.2
        dy=(delays[3]-delays[2])*1500/.2
        # Near vertical incidence has no reliable horizontal bearing. Keep an
        # established nearby target on fresh valid pings, without adding a ray.
        if math.hypot(dx,dy)<.1:
            return self.target if self.target and math.dist(pose[:2],self.target)<.3 else None
        bearing=math.atan2(dy,dx)+pose[3]
        if self.rays and math.dist(pose[:2],self.rays[-1][:2])<.3:return self.target
        self.rays.append((pose[0],pose[1],bearing));self.rays=self.rays[-120:]
        aa=ab=bb=ac=bc=0.
        for x,y,a in self.rays:
            nx,ny=-math.sin(a),math.cos(a);c=nx*x+ny*y
            aa+=nx*nx;ab+=nx*ny;bb+=ny*ny;ac+=nx*c;bc+=ny*c
        det=aa*bb-ab*ab
        if det<.0001*(aa+bb)**2:return None
        x,y=(ac*bb-bc*ab)/det,(bc*aa-ac*ab)/det
        if not (self.bounds[0]<x<self.bounds[1] and self.bounds[2]<y<self.bounds[3]):return None
        residual=sum((-(x-rx)*math.sin(a)+(y-ry)*math.cos(a))**2 for rx,ry,a in self.rays)/len(self.rays)
        if residual>.04:return None
        self.target=[x,y]
        return self.target


PINGER_Z=-1.85  # pinger di dasar drum: lantai −2 m + 0,15 m (knob kalibrasi kolam)


def pinger_relative(packet,pose,max_sin=.6):
    """Posisi pinger dari satu ping relatif ke kapal (TDOA → arah, beda kedalaman → jarak), bebas galat estimator.
    None bila jauh (sudut > asin(max_sin)) atau paket tak valid."""
    delays=packet.get('tdoa_s') if isinstance(packet,dict) else None
    if not isinstance(delays,list) or len(delays)!=4 or len(pose)!=4:return None
    if not all(isinstance(v,(int,float)) and math.isfinite(v) for v in delays):return None
    ux=(delays[1]-delays[0])*1500/.2;uy=(delays[3]-delays[2])*1500/.2
    s=math.hypot(ux,uy);h=pose[2]-PINGER_Z
    if s>=max_sin or h<=0:return None
    k=h/math.sqrt(1-s*s);c,sn=math.cos(pose[3]),math.sin(pose[3])
    return [pose[0]+k*(ux*c-uy*sn),pose[1]+k*(ux*sn+uy*c)]
