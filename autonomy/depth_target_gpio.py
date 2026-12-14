
#!/usr/bin/env python3

import subprocess
import time

from pymavlink import mavutil
from auv_autonomy.pixhawk_link import PixhawkLink, NEUTRAL


# ==================================================
# CONFIGURATION
# ==================================================

GPIO_CHIP = "gpiochip0"
GPIO_OFFSET = "106"

CONNECTION = "udpin:127.0.0.1:14551"

POLL_INTERVAL = 0.02
DEBOUNCE_TIME = 0.05

# DEPTH CONTROLLER
DEPTH_TARGET = 0.30       # meter
DEPTH_KP = 0.5
DEPTH_DEADBAND = 0.02

MIN_VERTICAL = 0.40
MAX_VERTICAL = 3.0

CONTROL_INTERVAL = 0.1
PRESSURE_TIMEOUT = 1.5

# SCALED_PRESSURE2.press_abs menggunakan hPa
WATER_DENSITY = 997.0
GRAVITY = 9.80665

armed_state = False
link = None

pressure_reference = None
latest_pressure = None
last_pressure_time = 0.0


# ==================================================
# GPIO
# ==================================================

def read_gpio():
    try:
        result = subprocess.run(
            [
                "gpioget",
                "--bias=pull-up",
                GPIO_CHIP,
                GPIO_OFFSET
            ],
            capture_output=True,
            text=True,
            check=True
        )

        return int(result.stdout.strip().split("=")[-1])

    except Exception as error:
        print(f"[ERROR] GPIO: {error}")
        return None


# ==================================================
# MAVLINK
# ==================================================

def send_xyzr(xyzr):

    M = link.M

    link.link.mav.heartbeat_send(
        M.MAV_TYPE_GCS,
        M.MAV_AUTOPILOT_INVALID,
        0,
        0,
        0
    )

    link.link.mav.manual_control_send(
        link.link.target_system,
        *xyzr,
        0
    )


def wait_armed_state(expected, timeout=5):

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:

        msg = link.link.recv_match(
            type="HEARTBEAT",
            blocking=True,
            timeout=0.5
        )

        if msg is None:
            continue

        current = bool(
            msg.base_mode &
            mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED
        )

        if current == expected:
            return True

    return False


def read_pressure():

    global latest_pressure, last_pressure_time

    while True:

        msg = link.link.recv_match(
            type="SCALED_PRESSURE2",
            blocking=False
        )

        if msg is None:
            break

        latest_pressure = float(msg.press_abs)
        last_pressure_time = time.monotonic()

    return latest_pressure


# ==================================================
# DEPTH CALCULATION
# ==================================================

def pressure_to_depth(pressure):

    if pressure_reference is None:
        return None

    pressure_difference = pressure - pressure_reference

    depth = (
        pressure_difference * 100.0
        / (WATER_DENSITY * GRAVITY)
    )

    return depth


# ==================================================
# VERTICAL INPUT
# ==================================================

def make_vertical_input(command):

    """
    command positif = DESCEND
    command negatif = ASCEND

    MANUAL_CONTROL.z:
    500 = netral
    di bawah 500 = descend
    di atas 500 = ascend
    """

    if abs(command) < 0.001:
        z_value = 500

    else:

        if abs(command) < MIN_VERTICAL:
            command = (
                MIN_VERTICAL if command > 0
                else -MIN_VERTICAL
            )

        command = max(
            -MAX_VERTICAL,
            min(MAX_VERTICAL, command)
        )

        z_value = 500 - int(round(command * 500))

    z_value = max(0, min(1000, z_value))

    return (0, 0, z_value, 0)


# ==================================================
# ARM
# ==================================================

def arm_vehicle():

    global armed_state
    global pressure_reference

    print("\n========== ARM ==========")

    print("[INFO] Reading pressure sensor...")

    deadline = time.monotonic() + 5.0

    while time.monotonic() < deadline:

        send_xyzr(NEUTRAL)

        pressure = read_pressure()

        if pressure is not None:
            break

        time.sleep(CONTROL_INTERVAL)

    if pressure is None:
        print("[ERROR] SCALED_PRESSURE2 tidak diterima")
        return False

    pressure_reference = pressure

    print(
        f"[OK] Pressure reference: "
        f"{pressure_reference:.2f} hPa"
    )

    print("[INFO] Sending neutral input...")

    deadline = time.monotonic() + 1.0

    while time.monotonic() < deadline:
        send_xyzr(NEUTRAL)
        time.sleep(CONTROL_INTERVAL)

    print("[INFO] Sending ARM command...")

    if not link._arm(1):
        print("[ERROR] ARM command gagal")
        return False

    if not wait_armed_state(True):
        print("[ERROR] Status ARM tidak terkonfirmasi")
        return False

    armed_state = True
    link.armed = True

    print("[OK] VEHICLE ARMED")
    print("[OK] Mode MANUAL")
    print(f"[OK] Depth Target: {DEPTH_TARGET:.2f} m")

    return True


# ==================================================
# DISARM
# ==================================================

def disarm_vehicle():

    global armed_state

    if not armed_state:
        return True

    print("\n========== DISARM ==========")

    deadline = time.monotonic() + 0.5

    while time.monotonic() < deadline:
        send_xyzr(NEUTRAL)
        time.sleep(CONTROL_INTERVAL)

    print("[INFO] Sending DISARM command...")

    ack_ok = link._arm(0)

    if ack_ok and wait_armed_state(False):

        armed_state = False
        link.armed = False

        print("[OK] VEHICLE DISARMED")
        return True

    print("[ERROR] DISARM belum terkonfirmasi")
    print("[SAFETY] Gunakan emergency power cutoff jika diperlukan")

    return False


# ==================================================
# DEPTH CONTROL
# ==================================================

def update_depth():

    pressure = read_pressure()

    if (
        pressure is None
        or time.monotonic() - last_pressure_time > PRESSURE_TIMEOUT
    ):

        print("[ERROR] SCALED_PRESSURE2 timeout")
        return False

    depth_actual = pressure_to_depth(pressure)

    if depth_actual is None:
        return False

    error = DEPTH_TARGET - depth_actual

    if abs(error) <= DEPTH_DEADBAND:

        vertical_command = 0.0

    else:

        vertical_command = DEPTH_KP * error

    vertical_command = max(
        -MAX_VERTICAL,
        min(MAX_VERTICAL, vertical_command)
    )

    xyzr = make_vertical_input(vertical_command)

    send_xyzr(xyzr)

    return depth_actual, error, vertical_command, xyzr[2]


# ==================================================
# MAIN
# ==================================================

def main():

    global link, armed_state

    print("====================================")
    print("         GPIO DEPTH CONTROL")
    print("====================================")
    print(f"GPIO Chip      : {GPIO_CHIP}")
    print(f"GPIO Offset    : {GPIO_OFFSET}")
    print(f"Depth Target   : {DEPTH_TARGET:.2f} m")
    print("Mode           : MANUAL")
    print("Sensor         : SCALED_PRESSURE2")
    print("Trigger        : HIGH -> LOW")
    print("------------------------------------")

    print(f"[INFO] Pixhawk connection: {CONNECTION}")

    try:
        link = PixhawkLink(CONNECTION, required_mode="MANUAL")

    except Exception as error:
        print(f"[ERROR] Connection failed: {error}")
        return

    print("[OK] Pixhawk connected")

    if link.link.motors_armed():

        print("[ERROR] Pixhawk sudah ARM.")
        print("[INFO] DISARM terlebih dahulu.")

        link.close()
        return

    previous_input = read_gpio()

    if previous_input is None:
        link.close()
        return

    if previous_input == 0:

        print("[ERROR] Tombol sedang LOW.")
        print("[INFO] Lepaskan tombol terlebih dahulu.")

        link.close()
        return

    last_control_print = 0.0

    print("\n[READY] Menunggu tombol GPIO...")

    try:

        while True:

            current_input = read_gpio()

            if current_input is None:
                time.sleep(POLL_INTERVAL)
                continue

            # DEPTH CONTROL

            if armed_state:

                result = update_depth()

                if result is False:

                    print("[SAFETY] Data pressure hilang.")
                    disarm_vehicle()

                elif time.monotonic() - last_control_print >= 0.5:

                    depth, error, vertical, z_value = result

                    print(
                        f"[DEPTH] "
                        f"Target={DEPTH_TARGET:.2f} | "
                        f"Actual={depth:.3f} | "
                        f"Error={error:.3f} | "
                        f"Vertical={vertical:.3f} | "
                        f"Z={z_value}"
                    )

                    last_control_print = time.monotonic()

            # GPIO FALLING EDGE

            if previous_input == 1 and current_input == 0:

                time.sleep(DEBOUNCE_TIME)

                confirmed_input = read_gpio()

                if confirmed_input == 0:

                    if not armed_state:
                        arm_vehicle()

                    else:
                        disarm_vehicle()

                    print(
                        f"[STATE] ARMED = {int(armed_state)}"
                    )

                    while True:

                        release_state = read_gpio()

                        if release_state == 1:
                            break

                        time.sleep(POLL_INTERVAL)

                    current_input = 1

            previous_input = current_input

            time.sleep(POLL_INTERVAL)

    except KeyboardInterrupt:

        print("\n[STOP] Program dihentikan.")

    finally:

        if armed_state:
            print("[SAFETY] Attempting DISARM...")
            disarm_vehicle()

        if link is not None:
            link.close()

        print("[INFO] Connection closed.")


if __name__ == "__main__":
    main()
