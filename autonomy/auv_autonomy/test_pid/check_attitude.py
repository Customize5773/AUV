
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
# PEMBACAAN ATTITUDE DAN DEPTH
# ============================================================

print("\n==========================================")
print("          AKTUAL ATTITUDE ROV")
print("==========================================")
print("Tekan CTRL+C untuk berhenti.\n")

try:
    while True:

        # ------------------------------------
        # BACA ATTITUDE
        # ------------------------------------

        attitude = master.recv_match(
            type="ATTITUDE",
            blocking=True,
            timeout=2
        )

        if attitude is None:
            print("Menunggu data ATTITUDE...")
            continue

        roll = math.degrees(attitude.roll)
        pitch = math.degrees(attitude.pitch)
        yaw = math.degrees(attitude.yaw) % 360

        # ------------------------------------
        # BACA KEDALAMAN
        # ------------------------------------

        position = master.recv_match(
            type="GLOBAL_POSITION_INT",
            blocking=True,
            timeout=2
        )

        if position is None:
            depth_cm = None
        else:
            # relative_alt dalam millimeter
            # Kedalaman positif ke bawah
            depth_cm = -position.relative_alt / 10.0

        # ------------------------------------
        # TAMPILKAN DATA
        # ------------------------------------

        if depth_cm is not None:
            print(
                f"ROLL: {roll:8.2f} deg | "
                f"PITCH: {pitch:8.2f} deg | "
                f"YAW: {yaw:8.2f} deg | "
                f"DEPTH: {depth_cm:8.2f} cm"
            )
        else:
            print(
                f"ROLL: {roll:8.2f} deg | "
                f"PITCH: {pitch:8.2f} deg | "
                f"YAW: {yaw:8.2f} deg | "
                f"DEPTH: Menunggu data..."
            )

except KeyboardInterrupt:
    print("\nPembacaan dihentikan.")

finally:
    master.close()
    print("Koneksi ditutup.")
