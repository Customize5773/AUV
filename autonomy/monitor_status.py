
from pymavlink import mavutil

CONNECTION = "udpin:127.0.0.1:14552"

link = mavutil.mavlink_connection(CONNECTION)

print("[MONITOR] Menunggu STATUSTEXT Pixhawk...")

while True:
    msg = link.recv_match(
        type=["STATUSTEXT", "HEARTBEAT"],
        blocking=True,
        timeout=2
    )

    if msg is None:
        continue

    if msg.get_type() == "STATUSTEXT":
        print(
            f"[STATUSTEXT] severity={msg.severity} "
            f"text={msg.text}",
            flush=True
        )

    elif msg.get_type() == "HEARTBEAT":
        mode = mavutil.mode_string_v10(msg)
        armed = bool(
            msg.base_mode &
            mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED
        )
        print(
            f"[STATE] Mode={mode} ARMED={armed}",
            flush=True
        )
