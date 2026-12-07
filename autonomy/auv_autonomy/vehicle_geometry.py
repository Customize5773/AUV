"""Training collision bounds from the packaged visual mesh, in FLU metres."""
from itertools import product
import math

# Batas badan AUV (FLU, meter) dari mesh sauvc_2027_v1, 6 desimal seperti ekspor OBJ.
# Simulator memverifikasi kecocokan dengan mesh pada test_vehicle_geometry.
HULL_MIN=(-0.259243,-0.193438,-0.1)
HULL_MAX=(0.259243,0.193438,0.1)
HULL_SIZE=tuple(b-a for a,b in zip(HULL_MIN,HULL_MAX))
HULL_CENTER=tuple((a+b)/2 for a,b in zip(HULL_MIN,HULL_MAX))
HULL_CORNERS=tuple(product(*zip(HULL_MIN,HULL_MAX)))
PICKUP_X=0.
PICKUP_Z=-.21
# Settled ball center 4 cm above floor; drum rim 32 cm above floor.
PICKUP_RIM_CLEARANCE=.04-PICKUP_Z+HULL_MIN[2]-.32
COMPACT_SPLIT_Z = .075
COMPACT_RADIUS = .24999
# Vertical gap at the upper shoulder and radial gap for a 2 cm approach offset.
COMPACT_RIM_CLEARANCE = min(.04-PICKUP_Z+COMPACT_SPLIT_Z-.32,
                            .28-COMPACT_RADIUS-.02)
COMPACT_CAMERA_TILT = .72
BOTTOM_CAMERA_POSITION=(.16,0.,-.12)
STOWED_CORNERS=HULL_CORNERS+tuple(product((PICKUP_X-.062,PICKUP_X+.062),(-.062,.062),(PICKUP_Z-.054,-.09)))


def qualification_start_x(yaw):
    return -min(a*math.cos(yaw)-b*math.sin(yaw) for a,b,_ in HULL_CORNERS)
