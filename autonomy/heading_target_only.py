
import time

from auv_autonomy.pixhawk_link import PixhawkLink, NEUTRAL
from auv_autonomy.arm_switch import read_switch


# ============================================================
# KONFIGURASI
# ============================================================

CONNECTION = "udpin:127.0.0.1:14551"

# HEADING TARGET RELATIF
YAW_TARGET_DEG = 20.0

# KONTROL YAW
YAW_KP = 8.0
YAW_MAX = 225
YAW_DEADBAND = 2.0

# INTERVAL
CONTROL_INTERVAL = 0.05
LOG_INTERVAL = 1.0
POLL_INTERVAL = 0.01
DEBOUNCE_TIME = 0.10

# DURASI KONTROL YAW
MISSION_DURATION = 15.0

# NETRAL MANUAL CONTROL
NEUTRAL_CONTROL = (0, 0, 500, 0)


# ============================================================
# GPIO
# ============================================================

def read_button():
    return read_switch()


def wait_arm_switch():

    print("\n=== MENUNGGU ARM ===", flush=True)
    print("Switch pin 31: HIGH (terbuka) = ARM | LOW (GND) = DISARM", flush=True)

    while read_button() != 0:
        time.sleep(POLL_INTERVAL)

    print("[GPIO] OFF terdeteksi. Menunggu ARM...", flush=True)

    while True:

        if read_button() == 1:

            time.sleep(DEBOUNCE_TIME)

            if read_button() == 1:

                print("[GPIO] SWITCH ARM TERDETEKSI", flush=True)
                return

        time.sleep(POLL_INTERVAL)


def check_off_switch():

    if read_button() == 0:
        print("\n[GPIO] SWITCH OFF TERDETEKSI", flush=True)
        return True

    return False


# ============================================================
# HEADING
# ============================================================

def read_heading(link):

    heading = link.get_heading()

    if heading is None:
        return None

    return float(heading) % 360.0


def calculate_relative_heading(heading, heading_offset):

    relative = heading - heading_offset

    relative = (relative + 180.0) % 360.0 - 180.0

    return relative


def initialize_heading(link):

    print("\n=== INITIALISASI HEADING ===", flush=True)

    start_time = time.monotonic()

    while True:

        if not link.link.motors_armed():
            raise RuntimeError("Kendaraan DISARM saat membaca heading")

        heading = read_heading(link)

        if heading is not None:
            break

        if time.monotonic() - start_time > 5.0:
            raise RuntimeError("Timeout membaca heading")

        time.sleep(0.05)

    heading_offset = heading

    print(f"[HEADING] RAW AWAL = {heading:.2f} deg", flush=True)
    print(f"[HEADING] RESET = {heading_offset:.2f} deg", flush=True)
    print("[HEADING] RELATIF AWAL = 0.00 deg", flush=True)

    return heading_offset


# ============================================================
# KONTROL YAW
# ============================================================

def calculate_yaw_output(current_heading, target_heading):

    error = (
        target_heading - current_heading + 180.0
    ) % 360.0 - 180.0

    if abs(error) <= YAW_DEADBAND:
        return 0, error

    output = YAW_KP * error

    output = max(
        -YAW_MAX,
        min(YAW_MAX, output)
    )

    return int(output), error


# ============================================================
# MANUAL CONTROL
# ============================================================

def send_manual_control(link, x, y, z, r):

    link.set_manual_control(x, y, z, r)


def send_neutral(link):

    send_manual_control(
        link,
        *NEUTRAL_CONTROL
    )


# ============================================================
# ARM DAN ALT_HOLD
# ============================================================

def arm_vehicle(link):

    print("\n=== ARMING ===", flush=True)

    if link.link.flightmode != "ALT_HOLD":

        if not link.set_mode("ALT_HOLD"):
            raise RuntimeError("Gagal masuk ALT_HOLD")

    print("[MODE] ALT_HOLD aktif", flush=True)

    link.hold(NEUTRAL, 0.5)

    print("[ARM] Mengirim perintah ARM...", flush=True)

    link.arm()

    if not link.link.motors_armed():
        raise RuntimeError("ARM tidak terkonfirmasi")

    print("[ARM] Berhasil dikonfirmasi", flush=True)

    link.hold(NEUTRAL, 0.5)

    return initialize_heading(link)


# ============================================================
# PROGRAM HEADING TARGET
# ============================================================

def heading_target_mission(link, heading_offset):

    print("\n========== HEADING TARGET DIMULAI ==========", flush=True)

    print(
        f"[CONFIG] TARGET YAW = {YAW_TARGET_DEG:+.2f} deg"
        f" | DURASI = {MISSION_DURATION:.1f} s",
        flush=True
    )

    mission_start = time.monotonic()
    mission_end = mission_start + MISSION_DURATION

    last_control_time = 0.0
    last_log_time = 0.0

    relative_heading = 0.0
    yaw_error = 0.0
    yaw_output = 0

    print("[MISSION] Kontrol heading aktif", flush=True)

    while True:

        if check_off_switch():
            send_neutral(link)
            return

        if not link.link.motors_armed():
            raise RuntimeError("Pixhawk berubah menjadi DISARM")

        if link.link.flightmode != "ALT_HOLD":
            raise RuntimeError("Mode berubah dari ALT_HOLD")

        now = time.monotonic()

        # --------------------------------------------
        # BACA HEADING
        # --------------------------------------------

        heading = read_heading(link)

        if heading is None:
            send_neutral(link)
            raise RuntimeError("Data heading tidak tersedia")

        relative_heading = calculate_relative_heading(
            heading,
            heading_offset
        )

        # --------------------------------------------
        # STATUS MISI
        # --------------------------------------------

        mission_active = now < mission_end

        # --------------------------------------------
        # KONTROL YAW
        # --------------------------------------------

        yaw_output, yaw_error = calculate_yaw_output(
            relative_heading,
            YAW_TARGET_DEG
        )

        if now - last_control_time >= CONTROL_INTERVAL:

            if mission_active:

                # X = surge
                # Y = sway
                # Z = netral agar ALT_HOLD bekerja
                # R = yaw controller

                send_manual_control(
                    link,
                    0,
                    0,
                    500,
                    yaw_output
                )

            else:

                # Durasi selesai: hentikan perintah yaw.
                send_neutral(link)

            last_control_time = now

        # --------------------------------------------
        # LOG
        # --------------------------------------------

        if now - last_log_time >= LOG_INTERVAL:

            print(
                f"[YAW] ACTIVE={mission_active}"
                f" | RAW={heading:.2f} deg"
                f" | RESET={heading_offset:.2f} deg"
                f" | CURRENT={relative_heading:+.2f} deg"
                f" | TARGET={YAW_TARGET_DEG:+.2f} deg"
                f" | ERROR={yaw_error:+.2f} deg"
                f" | OUTPUT={yaw_output}",
                flush=True
            )

            last_log_time = now

        # --------------------------------------------
        # MISI SELESAI
        # --------------------------------------------

        if not mission_active:

            print(
                "\n[MISSION] Durasi selesai."
                " Perintah yaw dinetralkan.",
                flush=True
            )

            print(
                "[HOLD] ALT_HOLD tetap aktif."
                " Menunggu GPIO OFF...",
                flush=True
            )

            send_neutral(link)

            while True:

                if check_off_switch():
                    send_neutral(link)
                    return

                if not link.link.motors_armed():
                    raise RuntimeError("Pixhawk berubah menjadi DISARM")

                if link.link.flightmode != "ALT_HOLD":
                    raise RuntimeError("Mode berubah dari ALT_HOLD")

                time.sleep(0.05)

        time.sleep(0.005)


# ============================================================
# DISARM
# ============================================================

def disarm_vehicle(link):

    print("\n=== PROSES DISARM ===", flush=True)

    if link.link.motors_armed():

        send_neutral(link)

        link.hold(NEUTRAL, 0.5)

        if link.link.flightmode != "MANUAL":

            if not link.set_mode("MANUAL"):
                raise RuntimeError("Gagal kembali ke MANUAL")

        print("[MODE] MANUAL aktif", flush=True)

        if not link.disarm():
            raise RuntimeError("DISARM tidak terkonfirmasi")

    print("[DISARM] Berhasil", flush=True)


# ============================================================
# MAIN
# ============================================================

def main():

    link = None

    try:

        print("====================================")
        print("       AUV HEADING TARGET ONLY")
        print("====================================")

        print(
            f"[CONFIG] YAW TARGET = {YAW_TARGET_DEG:+.2f} deg",
            flush=True
        )

        link = PixhawkLink(
            CONNECTION,
            required_mode="MANUAL"
        )

        if link.link.flightmode != "MANUAL":
            raise RuntimeError("Mode awal harus MANUAL")

        if link.link.motors_armed():
            raise RuntimeError("Kendaraan harus DISARM")

        print("[MAVLINK] Pixhawk terhubung", flush=True)
        print("[STATUS] MANUAL | DISARM", flush=True)

        wait_arm_switch()

        heading_offset = arm_vehicle(link)

        heading_target_mission(link, heading_offset)

        disarm_vehicle(link)

        print("[SYSTEM] Program selesai", flush=True)

    except KeyboardInterrupt:

        print("\n[EXIT] Program dihentikan", flush=True)

    finally:

        if link is not None:

            try:

                if link.link.motors_armed():

                    print(
                        "[SAFETY] Netral dan DISARM...",
                        flush=True
                    )

                    send_neutral(link)
                    link.hold(NEUTRAL, 0.5)

                    if link.link.flightmode != "MANUAL":
                        link.set_mode("MANUAL")

                    link.disarm()

            except Exception as error:

                print(f"[WARNING] {error}", flush=True)

            link.close()

        print("[EXIT] Program selesai", flush=True)


if __name__ == "__main__":
    main()
