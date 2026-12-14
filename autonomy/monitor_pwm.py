
from pymavlink import mavutil
import time

CONNECTION = "udpin:127.0.0.1:14552"

print("[MONITOR] Menunggu data Pixhawk...", flush=True)

link = mavutil.mavlink_connection(CONNECTION)

while True:
    msg = link.recv_match(
        type=["HEARTBEAT", "SERVO_OUTPUT_RAW"],
        blocking=True,
        timeout=2
    )

    if msg is None:
        print("[WARNING] Tidak ada data MAVLink", flush=True)
        continue

    if msg.get_type() == "HEARTBEAT":
        mode = mavutil.mode_string_v10(msg)
        armed = bool(
            msg.base_mode &
            mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED
        )
        print(
            f"[MODE] {mode} | ARMED={armed}",
            flush=True
        )

    elif msg.get_type() == "SERVO_OUTPUT_RAW":
        values = [
            getattr(msg, f"servo{i}_raw", 0)
            for i in range(1, 9)
        ]
        print(
            f"[PWM] {values}",
            flush=True
        )
