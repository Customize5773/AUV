"""Orange striped gate detection from RGB frames; no world coordinates."""
import math
import numpy as np


def decode_rgb(data, width, height, step, encoding='rgb8'):
    if encoding not in ('rgb8', 'bgr8') or width <= 0 or height <= 0 or step < width * 3:
        return None
    try:
        rgb = np.frombuffer(data, dtype=np.uint8).reshape(height, step)[:, :width * 3]
        rgb = rgb.reshape(height, width, 3)
    except (ValueError, TypeError, BufferError):
        return None
    if encoding == 'bgr8':
        rgb = rgb[:, :, ::-1]
    return rgb


def detect_gate(data, width, height, step, encoding='rgb8'):
    rgb = decode_rgb(data, width, height, step, encoding)
    if rgb is None:
        return None
    result = _detect_gate_rgb(rgb, width)
    if result is not None:
        return result
    # Median limits the bright near-floor bias when the gate is in distant haze.
    levels = np.median(rgb[::4, ::4], axis=(0, 1))
    if not (levels[1] > levels[0]*1.1 and levels[2] > levels[0]*1.1):
        return None
    # Bounded grey-world fallback for blue/green casts; keep the original post geometry.
    gains = np.clip(levels[1] / np.maximum(levels, 1.), .5, 2.)
    balanced = np.clip(np.rint(rgb * gains.astype(np.float32)), 0, 255).astype(np.uint8)
    return _detect_gate_rgb(balanced, width)


def _detect_gate_rgb(rgb, width):
    r, g, b = (rgb[:, :, i].astype(np.int16) for i in range(3))
    # The reverse side is shaded; colour ratios survive the lower brightness.
    mask = (r > 40) & (g > 15) & (g < r * .8) & (r > b * 2) & (g > b * 1.5)
    # Baris oranye selebar >25% gambar = struktur mendatar (tali lintasan berbayang), bukan tiang: buang dulu.
    mask[mask.sum(axis=1) > .25 * width] = False
    columns = np.flatnonzero(mask.sum(axis=0) >= 5)
    if not len(columns):
        return None
    groups = np.split(columns, np.flatnonzero(np.diff(columns) > 3) + 1)
    # Reject posts from different lanes using their projected width/height ratio.
    pairs=[]
    for i,a in enumerate(groups):
        ya=np.flatnonzero(mask[:,a].any(axis=1))
        for b in groups[i+1:]:
            yb=np.flatnonzero(mask[:,b].any(axis=1))
            if len(ya)<10 or len(yb)<10:continue
            ha,hb=ya[-1]-ya[0]+1,yb[-1]-yb[0]+1
            # Tiang tegak; tali lintasan kuning-berbayang (tampak oranye) mendatar -> tolak kelompok yang tidak tinggi.
            if ha<2*len(a) or hb<2*len(b):continue
            span=abs(float(a.mean()-b.mean()))
            if span<15 or min(ha,hb)/max(ha,hb)<.65 or not .65<span/max(ha,hb)<3.:continue
            pairs.append((int(mask[:,a].sum()+mask[:,b].sum()),a,b))
    if not pairs:return None
    _,a,b=max(pairs,key=lambda p:p[0]);groups=[a,b]
    left,right=sorted(float(c.mean()) for c in groups)
    span=right-left
    focal = width / (2 * math.tan(1.22173 / 2))
    chosen = np.concatenate(groups)
    ys = np.flatnonzero(mask[:, chosen].any(axis=1))
    return {'bearing': -math.atan(((left + right) / 2 - (width - 1) / 2) / focal),
            'distance': focal * 1.55 / span, 'span': span,
            'center': (left + right) / 2,
            'bbox': [int(chosen.min()), int(ys.min()), int(chosen.max())+1, int(ys.max())+1]}
