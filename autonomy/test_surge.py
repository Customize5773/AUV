#!/usr/bin/env python3

import time
from pymavlink import mavutil

# =========================================
# CONFIGURATION
# =========================================

CONNECTION = "udpin:127.0.0.1:14551"
SURGE_POWER = 100
TEST_DURATION = 1.0
SEND_RATE = 10

# Default pymavlink GCS system ID
SOURCE_SYSTEM = 255
SOURCE_COMPONENT = 190


# =========================================
# MAVLINK
# =========================================

def connect():
    print("[INFO] Connecting to Pixhawk...")

    master = mavutil.mavlink_connection(
        CONNECTION,
        source_system=SOURCE_SYSTEM,
        source_component=SOURCE_COMPONENT
    )

    heartbeat = master.wait_heartbeat(timeout=15)

    if heartbeat is None:
        raise TimeoutError("Pixhawk heartbeat timeout")

    print("[OK] Pixhawk connected")
    print("System ID:", master.target_system)
    print("Component ID:", master.target_component)
    print("Mode:", master.flightmode)

    return master


def update_heartbeat(master):
    while True:
        msg = master.recv_match(
            type="HEARTBEAT",
            blocking=False
        )

        if msg is None:
            break


def check_vehicle(master):
    update_heartbeat(master)

    if master.flightmode != "ALT_HOLD":
        raise RuntimeError(
            f"Mode berubah! Sekarang: {master.flightmode}"
        )

    if not master.motors_armed():
        raise RuntimeError("Pixhawk tidak dalam kondisi ARMED")


# =========================================
# MANUAL CONTROL
# =========================================

def send_manual(master, x=0):
    master.mav.manual_control_send(
        master.target_system,
        int(x),     # X: Surge
        0,          # Y: Sway
        500,        # Z: Throttle neutral
        0,          # R: Yaw
        0           # Buttons
    )


def send_neutral(master, duration=1.0):
    print("[STOP] Sending neutral input")

    start = time.monotonic()

    while time.monotonic() - start < duration:
        send_manual(master, 0)
        time.sleep(1 / SEND_RATE)

    print("[OK] Neutral input sent")


# =========================================
# SURGE TEST
# =========================================

def test_surge(master, direction):

    check_vehicle(master)

    name = "FORWARD" if direction > 0 else "REVERSE"
    value = direction * SURGE_POWER

    print(f"\n[TEST] SURGE {name}")
    print("X =", value)

    start = time.monotonic()

    while time.monotonic() - start < TEST_DURATION:
        check_vehicle(master)
        send_manual(master, value)
        time.sleep(1 / SEND_RATE)

    send_neutral(master, 1.5)


# =========================================
# MAIN
# =========================================

def main():

    master = None

    try:
        master = connect()

        if master.flightmode != "ALT_HOLD":
            raise RuntimeError(
                "Pilih ALT_HOLD melalui QGroundControl terlebih dahulu"
            )

        print("\n========== SURGE TEST ==========")
        print("Mode       : ALT_HOLD")
        print("Surge power:", SURGE_POWER)
        print("Duration   :", TEST_DURATION)
        print("================================")

        print("\nPERIKSA SEBELUM MELANJUTKAN:")
        print("- AUV berada di lingkungan uji terkendali.")
        print("- Thruster terendam sesuai ketentuan pabrikan.")
        print("- Area sekitar thruster bebas dari orang.")
        print("- Emergency stop siap digunakan.")
        print("- QGC siap untuk DISARM.")
        print("- SYSID_MYGCS Pixhawk bernilai 255.")
        print("- Maneuver mode aktif (RollPitch = 0).")

        confirm = input("\nKetik SURGE untuk melanjutkan: ")

        if confirm != "SURGE":
            print("[CANCEL] Test cancelled")
            return

        check_vehicle(master)

        # Neutralize joystick input hold state
        send_neutral(master, 1.5)

        input("\nTekan ENTER untuk menguji SURGE MAJU... ")
        test_surge(master, +1)

        input("\nPeriksa hasil maju. ENTER untuk SURGE MUNDUR... ")
        test_surge(master, -1)

        print("\n[DONE] Surge test completed")

    except KeyboardInterrupt:
        print("\n[STOP] Keyboard interrupt")

    except Exception as error:
        print("\n[ERROR]", error)

    finally:
        if master is not None:
            try:
                send_neutral(master, 1.5)
            except Exception as error:
                print("[WARNING] Neutral command failed:", error)

            master.close()


if __name__ == "__main__":
    main()
