"""Passive run of PixhawkSensorAdapter on a live link: receives only, prints packet status. No heartbeat, command or parameter transmission."""
import argparse, json, pathlib, sys, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'ros2_ws/src/sauvc_sim'))  # modul lama dipindah ke simulator
from sauvc_sim.pixhawk_sensors import PixhawkSensorAdapter
from sauvc_sim.state_estimation import StateEstimator


def run(link, seconds, clock=time.monotonic, adapter=None):
    a, e = adapter or PixhawkSensorAdapter(), StateEstimator(use_dvl=False, surface_pa=None)
    start = clock(); n = ok = 0; reasons = {}; last = None
    while clock() - start < seconds:
        msg = link.recv_match(blocking=True, timeout=.2)
        now = clock() - start
        if msg is not None and msg.get_type() != 'BAD_DATA':
            a.ingest(msg, now)
        p = a.packet(now)
        if p is None:
            reasons[a.reason] = reasons.get(a.reason, 0) + 1; continue
        n += 1
        try:
            if e.update(p): ok += 1; last = dict(yaw_rad=e.yaw, depth_m=-e.z, pressure_pa=p['pressure_pa'])
            else: reasons[e.reason] = reasons.get(e.reason, 0) + 1
        except ValueError as x:
            reasons[str(x)] = reasons.get(str(x), 0) + 1
    return dict(mode='passive_receive_only', packets=n, estimator_ok=ok, not_ready=reasons, last=last)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('device'); ap.add_argument('--seconds', type=float, default=10)
    args = ap.parse_args()
    if not 1 <= args.seconds <= 120 or not args.device.startswith('/dev/serial/by-id/') or not pathlib.Path(args.device).is_char_device():
        ap.error('need an existing /dev/serial/by-id/ device and 1-120 seconds')
    from pymavlink import mavutil
    link = mavutil.mavlink_connection(args.device, baud=115200, autoreconnect=False)
    try: result = run(link, args.seconds)
    finally: link.close()
    print(json.dumps(result, indent=2)); return 0 if result['estimator_ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
