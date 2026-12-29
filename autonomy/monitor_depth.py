"""Monitor kedalaman (baca saja, tidak mengirim apa pun ke Pixhawk). Bisa jalan bersamaan dengan run.py.

depth = EKF Bar30 dari GLOBAL_POSITION_INT (nilai yang dipakai ALT_HOLD dan run.py; VFR_HUD.alt di Pixhawk ini selalu 0).
bar30 = tekanan mentah SCALED_PRESSURE2 (hPa, ~+100 hPa per meter).
Jalankan: ~/AUV/.venv-vehicle/bin/python monitor_depth.py   (Ctrl-C berhenti)
"""
from pymavlink import mavutil

CONNECTION = "udpin:127.0.0.1:14552"

link = mavutil.mavlink_connection(CONNECTION)
pressure, mode, armed = None, "?", False
print("[DEPTH] Menunggu data Pixhawk...", flush=True)

while True:
    msg = link.recv_match(type=["GLOBAL_POSITION_INT", "SCALED_PRESSURE2", "HEARTBEAT"], blocking=True, timeout=2)
    if msg is None:
        print("[DEPTH] tidak ada data", flush=True)
        continue
    kind = msg.get_type()
    if kind == "HEARTBEAT" and msg.get_srcSystem() == 1:  # Pixhawk saja, bukan GCS
        mode = mavutil.mode_string_v10(msg)
        armed = bool(msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
    elif kind == "SCALED_PRESSURE2":
        pressure = msg.press_abs
    elif kind == "GLOBAL_POSITION_INT":
        bar = f"{pressure:.1f}" if pressure is not None else "-"
        print(f"depth {-msg.relative_alt / 1000:+.2f} m  bar30 {bar} hPa  {mode} {'ARMED' if armed else 'disarm'}", flush=True)
