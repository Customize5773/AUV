#!/usr/bin/env python3
"""Laporan uji ALT_HOLD dari .tlog (rekaman PixhawkLink atau MAVProxy). Hanya membaca.

Per segmen ARM: mode, kedalaman aktual vs target yang dikirim, heading vs target, stick.
Kedalaman = -VFR_HUD.alt (m, positif ke bawah). Target kedalaman dari SET_POSITION_TARGET_GLOBAL_INT,
heading dari SET_ATTITUDE_TARGET; keduanya hanya ada di rekaman PixhawkLink (log MAVProxy tidak memuatnya).

  ~/AUV/.venv-vehicle/bin/python tools/tlog_report.py ~/AUV/logs/trial_hari_minggu-....tlog [--every 1]
"""
import argparse
import math


def yaw_of(q):
    return math.degrees(2*math.atan2(q[3], q[0])) % 360


def wrap(d):
    return (d + 180) % 360 - 180


def rows(path):
    """(waktu, jenis, nilai) dari tlog; jenis: mode, armed, depth, heading, depth_t, heading_t, stick, text, ack."""
    from pymavlink import mavutil
    log = mavutil.mavlink_connection(path, dialect='ardupilotmega')
    t0 = None
    while True:
        m = log.recv_match()
        if m is None:
            return
        k = m.get_type()
        t0 = t0 if t0 is not None else m._timestamp
        t = m._timestamp - t0
        if k == 'HEARTBEAT' and m.get_srcSystem() == 1 and m.type != 6:  # 6 = GCS
            yield t, 'mode', mavutil.mode_string_v10(m)
            yield t, 'armed', bool(m.base_mode & 128)
        elif k == 'VFR_HUD':
            yield t, 'depth', -m.alt
        elif k == 'ATTITUDE':
            yield t, 'heading', math.degrees(m.yaw) % 360
            yield t, 'att', (math.degrees(m.roll), math.degrees(m.pitch), math.degrees(m.yawspeed))
        elif k == 'SET_POSITION_TARGET_GLOBAL_INT':
            yield t, 'depth_t', -m.alt
        elif k == 'SET_ATTITUDE_TARGET':
            yield t, 'heading_t', yaw_of(m.q)
        elif k == 'MANUAL_CONTROL':
            yield t, 'stick', (m.x, m.y, m.z, m.r)
            yield t, 'src', f'{m.get_srcSystem()}/{m.get_srcComponent()}'  # QGC 255/190, PixhawkLink baru 255/191
        elif k == 'STATUSTEXT':
            yield t, 'text', m.text
        elif k == 'COMMAND_ACK' and m.command != 410:  # 410: GET_HOME_POSITION gagal tiap 2 s tanpa GPS
            yield t, 'ack', (m.command, m.result)


def report(events, every=1.):
    state = dict(armed=False, mode='?')
    segments, seg, nxt = [], None, 0.
    lines = []
    for t, kind, value in events:
        state[kind] = value
        if kind in ('text', 'ack'):
            lines.append(f'{t:7.1f}  {kind}: {value}')
        if kind == 'mode' and seg is not None and value not in seg['modes']:
            seg['modes'].append(value)
        if kind == 'armed' and value and seg is None:
            seg = dict(start=t, modes=[state['mode']], depth_err=[], heading_err=[], depth_t=set(), heading_t=set(),
                       roll=[], pitch=[], yawrate=[], depth=[], src={})
            lines.append(f'{t:7.1f}  ARM ({state["mode"]})')
        elif kind == 'armed' and not value and seg is not None:
            seg['end'] = t; segments.append(seg); seg = None
            lines.append(f'{t:7.1f}  DISARM')
        if seg is None:
            continue
        if kind == 'depth' and 'depth_t' in state:
            seg['depth_err'].append(value - state['depth_t'])
        if kind == 'heading' and 'heading_t' in state:
            seg['heading_err'].append(wrap(value - state['heading_t']))
        if kind == 'att':
            for key, v in zip(('roll', 'pitch', 'yawrate'), value): seg[key].append(v)
        if kind == 'depth': seg['depth'].append(value)
        if kind == 'src': seg['src'][value] = seg['src'].get(value, 0) + 1
        if kind == 'depth_t': seg['depth_t'].add(round(value, 2))
        if kind == 'heading_t': seg['heading_t'].add(round(value))
        if t >= nxt:
            nxt = t + every
            f = lambda k, fmt: format(state[k], fmt) if k in state else '-'
            lines.append(f"{t:7.1f}  {state['mode']:9s} depth {f('depth', '5.2f')} (target {f('depth_t', '4.2f')})  "
                         f"heading {f('heading', '5.1f')} (target {f('heading_t', '5.1f')})  stick {state.get('stick', '-')}")
    if seg is not None:
        seg['end'] = None; segments.append(seg)
    return lines, segments


def sd(values):
    if len(values) < 2:
        return float('nan')
    mean = sum(values) / len(values)
    return math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))


def summary(seg):
    def stats(errors, unit):
        if not errors:
            return 'tidak ada target terkirim'
        tail = errors[len(errors)//2:]  # paruh akhir: setelah sempat mengejar target
        return (f'error maks {max(map(abs, errors)):.2f} {unit}, paruh akhir rata-rata {sum(tail)/len(tail):+.2f} '
                f'maks {max(map(abs, tail)):.2f} {unit}')
    end = f"{seg['end']:.1f}" if seg['end'] is not None else 'akhir log (tidak disarm!)'
    duration = (seg['end'] if seg['end'] is not None else seg['start']) - seg['start']
    senders = ', '.join(f'{k} {v / duration:.1f} Hz' if duration > 0 else f'{k} x{v}'
                        for k, v in sorted(seg['src'].items())) or '-'
    return (f"ARM {seg['start']:.1f}-{end} s, mode {'/'.join(seg['modes'])}\n"
            f"  stabilitas (SD): roll {sd(seg['roll']):.2f} deg, pitch {sd(seg['pitch']):.2f} deg, "
            f"yaw-rate {sd(seg['yawrate']):.2f} deg/s, depth {sd(seg['depth']):.3f} m\n"
            f"  pengirim MANUAL_CONTROL: {senders}"
            f"{'  <- LEBIH DARI SATU PENGIRIM' if len(seg['src']) > 1 else ''}\n"
            f"  target kedalaman {sorted(seg['depth_t']) or '-'} m: {stats(seg['depth_err'], 'm')}\n"
            f"  target heading {sorted(seg['heading_t']) or '-'} derajat: {stats(seg['heading_err'], 'derajat')}")


def self_check():
    ev = [(0, 'mode', 'ALT_HOLD'), (0, 'armed', True), (1, 'depth_t', .4), (1, 'heading_t', 90.),
          (2, 'depth', .1), (2, 'heading', 80.), (3, 'depth', .39), (3, 'heading', 89.), (4, 'armed', False)]
    _, [s] = report(ev)
    assert [round(e, 2) for e in s['depth_err']] == [-.3, -.01]
    assert [round(e) for e in s['heading_err']] == [-10, -1] and s['end'] == 4
    assert round(wrap(359 - 1)) == -2
    ev = [(0, 'armed', True), (1, 'att', (1., 0., 0.)), (2, 'att', (3., 0., 0.)), (2, 'src', '255/190'),
          (3, 'src', '255/191'), (4, 'armed', False)]
    _, [s] = report(ev)
    assert sd(s['roll']) == 1. and 'LEBIH DARI SATU' in summary(s)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('tlog')
    ap.add_argument('--every', type=float, default=1., help='jarak baris tabel (detik)')
    a = ap.parse_args()
    self_check()
    lines, segments = report(rows(a.tlog), a.every)
    print('\n'.join(lines))
    print('\n== RINGKASAN ==')
    print('\n'.join(map(summary, segments)) if segments else 'Tidak pernah ARM di log ini.')


if __name__ == '__main__':
    main()
