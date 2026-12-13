
import time
import math
from pymavlink import mavutil


# ============================================================
# KONFIGURASI UDP
# ============================================================

CONNECTION = "udpin:127.0.0.1:14551"
BAUDRATE = 115200


# ============================================================
# KONEKSI PIXHAWK
# ============================================================

print("Menghubungkan ke Pixhawk melalui MAVLink UDP...")

master = mavutil.mavlink_connection(
    CONNECTION,
    baud=BAUDRATE
)

print("Menunggu HEARTBEAT...")

master.wait_heartbeat(timeout=30)

print(
    f"Terhubung! System ID: {master.target_system} | "
    f"Component ID: {master.target_component}"
)


# ============================================================
# PEMBACAAN ROLL, PITCH, YAW
# ============================================================

print("\n==========================================")
print("          AKTUAL ATTITUDE ROV")
print("==========================================")
print("Tekan CTRL+C untuk berhenti.\n")

try:
    while True:

        msg = master.recv_match(
            type="ATTITUDE",
            blocking=True,
            timeout=2
        )

        if msg is None:
            print("Menunggu data ATTITUDE...")
            continue

        roll = math.degrees(msg.roll)
        pitch = math.degrees(msg.pitch)
        yaw = math.degrees(msg.yaw) % 360

        print(
            f"ROLL: {roll:8.2f} deg | "
            f"PITCH: {pitch:8.2f} deg | "
            f"YAW: {yaw:8.2f} deg"
        )

except KeyboardInterrupt:
    print("\nPembacaan dihentikan.")

finally:
    master.close()
    print("Koneksi ditutup.")
