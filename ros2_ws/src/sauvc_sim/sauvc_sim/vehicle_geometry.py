"""Training collision bounds from the packaged visual mesh, in FLU metres."""
from itertools import product
import math

# Batas badan AUV (FLU, meter) dari mesh sauvc_2027_v1; 31 Des mesh diskala ke ukuran kapal asli 48 x 40,5 x 20 cm.
# Simulator memverifikasi kecocokan dengan mesh pada test_vehicle_geometry.
HULL_MIN=(-0.24,-0.2025,-0.1)
HULL_MAX=(0.24,0.2025,0.1)
HULL_SIZE=tuple(b-a for a,b in zip(HULL_MIN,HULL_MAX))
HULL_CENTER=tuple((a+b)/2 for a,b in zip(HULL_MIN,HULL_MAX))
HULL_CORNERS=tuple(product(*zip(HULL_MIN,HULL_MAX)))
PICKUP_X=0.
PICKUP_Z=-.21
# Settled ball center 4 cm above floor; drum rim 32 cm above floor.
PICKUP_RIM_CLEARANCE=.04-PICKUP_Z+HULL_MIN[2]-.32
# Elektromagnet berkabel (17 Des, kapal asli juga): winch di tengah dasar hull; hull melayang di atas bibir drum.
MAGNET_WINCH_Z = HULL_MIN[2]   # dikirim ke contact_monitor.cc lewat SDF
MAGNET_MAX = .6                # panjang kabel maksimum (SDF winch_max)
MAGNET_HOVER = .08             # dasar hull di atas bibir drum saat ambil ulang (knob kalibrasi); 22 Des: .04 → turun kebablasan 4 cm, hull sentuh drum (penalti 5)
# Bola dibawa menggantung 0,2 m di bawah winch setelah ambil ulang (asal: 19–20 Des bola di rahang gripper menahan kapal; tetap).
MAGNET_CARRY = .2
MAGNET_SEARCH_Z = -1.09        # kamera bawah ~0,75 m di atas bola: bola 4 cm ~24 px (detektor min 18 px); knob kalibrasi
# Kabel yang dibutuhkan: dasar hull (bibir+hover) ke puncak bola di dasar drum (pusat 4 cm + jari-jari 2 cm).
# Kapal asli tanpa gripper (21 Des): titik terendah badan = dasar hull (mesh sauvc_2027_v1); hover dihitung dari sini.
BODY_BOTTOM_Z = HULL_MIN[2]
MAGNET_REACH = MAGNET_MAX-(.32+MAGNET_HOVER+MAGNET_WINCH_Z-BODY_BOTTOM_Z-.06)
COMPACT_SPLIT_Z = .075
COMPACT_RADIUS = .24999
# Vertical gap at the upper shoulder and radial gap for a 2 cm approach offset.
COMPACT_RIM_CLEARANCE = min(.04-PICKUP_Z+COMPACT_SPLIT_Z-.32,
                            .28-COMPACT_RADIUS-.02)
COMPACT_CAMERA_TILT = .72
BOTTOM_CAMERA_POSITION=(.16,0.,-.12)


def qualification_start_x(yaw):
    return -min(a*math.cos(yaw)-b*math.sin(yaw) for a,b,_ in HULL_CORNERS)


def envelope(pose):
    """Batas sumbu badan (min/max x, y, z) untuk pose (x,y,z,[roll,pitch,]yaw)."""
    x, y, z, yaw = *pose[:3], pose[-1]
    roll, pitch = pose[3:5] if len(pose) == 6 else (0., 0.)
    c, s = math.cos(yaw), math.sin(yaw)
    cr, sr, cp, sp = math.cos(roll), math.sin(roll), math.cos(pitch), math.sin(pitch)
    corners = []
    for a,b,d in HULL_CORNERS:  # ponytail: profil kompak (gripper) memakai batas hull juga, tambah sudut gripper bila dipakai lagi
        bx, by, bz = a, b*cr-d*sr, b*sr+d*cr
        bx, bz = bx*cp+bz*sp, -bx*sp+bz*cp
        corners.append((x+bx*c-by*s, y+bx*s+by*c, z+bz))
    return (min(p[0] for p in corners), max(p[0] for p in corners),
            min(p[1] for p in corners), max(p[1] for p in corners),
            min(p[2] for p in corners), max(p[2] for p in corners))
