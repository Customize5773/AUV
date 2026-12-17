"""Deterministic pool textures/UV meshes; no downloads or extra dependencies."""
import math
from pathlib import Path
import struct
import zlib


def png(path, size, pixel):
    def chunk(kind, data):
        return struct.pack('!I',len(data))+kind+data+struct.pack('!I',zlib.crc32(kind+data)&0xffffffff)
    raw=b''.join(b'\0'+bytes(c for x in range(size) for c in pixel(x,y,size)) for y in range(size))
    path.write_bytes(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!2I5B',size,size,8,2,0,0,0))+
                     chunk(b'IDAT',zlib.compress(raw,9))+chunk(b'IEND',b''))


def normal(x,y,n):
    # Riak periodik (frekuensi bulat agar mulus berulang tiap 1 m); lebih kuat dari versi 14 Nov agar terlihat dari bawah.
    u,v=2*math.pi*x/n,2*math.pi*y/n
    waves=((.22,3,2),(.16,5,-1),(.11,-2,7),(.07,9,4))
    dx=sum(a*fx*math.cos(fx*u+fy*v)/3 for a,fx,fy in waves)
    dy=sum(a*fy*math.cos(fx*u+fy*v)/3 for a,fx,fy in waves)
    length=math.sqrt(1+dx*dx+dy*dy)
    return tuple(round(127.5*(1+c/length)) for c in (-dx,-dy,1))


TILE_PX,TILES=128,4  # 4x4 keramik 0,5 m = tekstur 2 m


def caustics(n,cells=22,seed=7):
    """Jaringan garis terang kaustik (tepi sel Voronoi F2-F1 di torus), mulus berulang; 0..1."""
    import numpy as np
    rng=np.random.default_rng(seed);pts=rng.random((cells,2))*n
    y,x=np.mgrid[:n,:n].astype(float)
    x=x+6*np.sin(2*np.pi*y/n*2);y=y+6*np.sin(2*np.pi*x/n*3)  # sedikit liuk agar organik
    d=np.full((2,n,n),np.inf)
    for px,py in pts:
        for ox in (-n,0,n):
            for oy in (-n,0,n):
                r=np.hypot(x-px-ox,y-py-oy);d1=np.minimum(d[0],r);d[1]=np.minimum(d[1],np.maximum(d[0],r));d[0]=d1
    return np.exp(-(d[1]-d[0])/3.5)


def tile_image():
    n=TILE_PX*TILES;c=caustics(n)
    def pixel(x,y,_):
        if min(x%TILE_PX,y%TILE_PX)<2:base=(156,181,184)
        else:
            shade=round(2*math.sin(x*.17)*math.sin(y*.13));base=(205+shade,214+shade,218+shade)
        b=55*c[y,x]  # pantulan cahaya dasar (kaustik statis)
        return tuple(min(255,round(v+b)) for v in base)
    return n,pixel


def main():
    from sauvc_sim.rules2027 import floor_z
    import sys
    target=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[1]/'src/sauvc_sim/sauvc_sim/pool_assets'
    target.mkdir(exist_ok=True)
    png(target/'water-normal.png',128,normal)
    n,pixel=tile_image();png(target/'tile.png',n,pixel)
    (target/'water.obj').write_text('# Optical surface; decorative normals, not physical waves.\n'
        'v 0 0 0\nv 50 0 0\nv 50 25 0\nv 0 25 0\n'
        'vt 0 0\nvt 50 0\nvt 50 25\nvt 0 25\n'
        'vn 0 0 1\nvn 0 0 -1\nf 1/1/1 2/2/1 3/3/1\nf 1/1/1 3/3/1 4/4/1\n'
        'f 1/1/2 3/3/2 2/2/2\nf 1/1/2 4/4/2 3/3/2\n')  # sisi bawah: terlihat dari kamera bawah air
    rows=['# Liner follows collision floor; UV repeats every 2 m (4x4 tiles + caustics).']
    for i,(a,b) in enumerate(((0,1.8),(1.8,19.3),(19.3,50))):
        for x,y in ((a,0),(b,0),(b,25),(a,25)):rows.append(f'v {x} {y} {floor_z(x)+.001:.9g}')
        for x,y in ((a,0),(b,0),(b,25),(a,25)):rows.append(f'vt {x/2} {y/2}')
        slope=(floor_z(b)-floor_z(a))/(b-a);length=math.hypot(slope,1)
        rows.append(f'vn {-slope/length:.9g} 0 {1/length:.9g}')
        k=i*4+1
        for face in ((k,k+1,k+2),(k,k+2,k+3)):
            rows.append('f '+' '.join(f'{v}/{v}/{i+1}' for v in face))
    (target/'liner.obj').write_text('\n'.join(rows)+'\n')


if __name__=='__main__':main()
