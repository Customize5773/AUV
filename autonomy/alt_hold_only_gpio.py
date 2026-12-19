
import time

from auv_autonomy.pixhawk_link import PixhawkLink, NEUTRAL
from auv_autonomy.arm_switch import read_switch


# ============================================================
# KONFIGURASI
# ============================================================

CONNECTION = "udpin:127.0.0.1:14551"

# TARGET DEPTH
DEPTH_TARGET_CM = 80
DEPTH_TARGET_M = DEPTH_TARGET_CM / 100.0

DEPTH_TOLERANCE_M = 0.03

# KONTROL HEAVE PROPORSIONAL
HEAVE_MIN = 120
HEAVE_MAX = 1000
HEAVE_KP = 400.0

HEAVE_SLEW_RATE = 8

# KEAMANAN SENSOR DEPTH
DEPTH_DATA_TIMEOUT = 0.5
DEPTH_START_TIMEOUT = 10.0

# HEADING
HEADING_START_TIMEOUT = 5.0

# KONTROL YAW
YAW_KP = 8.0
YAW_MAX = 850
YAW_DEADBAND = 1.0

# INTERVAL
POLL_INTERVAL = 0.01
DEBOUNCE_TIME = 0.10
CONTROL_INTERVAL = 0.05
LOG_INTERVAL = 1.0

# SURFACE di akhir siklus (MANUAL): ALT_HOLD tidak naik di atas SURFACE_DEPTH Pixhawk,
# jadi naik ke permukaan pakai stick z langsung.
SURFACE_Z = 800          # 500 netral, 1000 naik penuh (kalibrasi di kolam)
SURFACE_DONE_M = 0.22    # selesai bila depth <= ini (Bar30 terbaca ~0,18 m saat kapal mengapung)
SURFACE_TIMEOUT = 15.0


# ============================================================
# GPIO
# ============================================================

def read_button():
    # Pin 31 HIGH = 1 (ARM); LOW = 0 (DISARM).
    # Lepas/putus/gagal baca = 0 (OFF).
    return read_switch()


def wait_arm_switch():

    print("\n=== MENUNGGU ARM ===", flush=True)

    print(
        "Switch pin 31: HIGH (terbuka) = ARM | LOW (tertutup ke GND) = DISARM",
        flush=True
    )

    while read_button() != 0:
        time.sleep(POLL_INTERVAL)

    print("[GPIO] OFF terdeteksi. Menunggu ARM...", flush=True)

    while True:

        if read_button() == 1:

            time.sleep(DEBOUNCE_TIME)

            if read_button() == 1:

                print(
                    "[GPIO] SWITCH ARM TERDETEKSI",
                    flush=True
                )

                return

        time.sleep(POLL_INTERVAL)


def check_off_switch():

    if read_button() == 0:

        print(
            "\n[GPIO] SWITCH OFF TERDETEKSI",
            flush=True
        )

        return True

    return False


# ============================================================
# HEADING RELATIF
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
    heading = None

    while heading is None:

        if not link.link.motors_armed():
            raise RuntimeError(
                "Kendaraan DISARM saat membaca heading"
            )

        heading = read_heading(link)

        if time.monotonic() - start_time > HEADING_START_TIMEOUT:

            raise RuntimeError(
                "Timeout membaca heading Pixhawk"
            )

        time.sleep(0.05)

    heading_offset = heading

    print(
        f"[HEADING] Heading mentah = {heading:.2f} deg",
        flush=True
    )

    print(
        f"[HEADING] Offset awal = {heading_offset:.2f} deg",
        flush=True
    )

    print(
        "[HEADING] Heading relatif = 0.00 deg",
        flush=True
    )

    return heading_offset


# ============================================================
# ARM DAN AKTIVASI ALT_HOLD
# ============================================================

def arm_vehicle(link):

    print("\n=== ARMING ===", flush=True)

    if link.link.flightmode != "ALT_HOLD":

        if not link.set_mode("ALT_HOLD"):
            raise RuntimeError("Gagal masuk ALT_HOLD")

    print("[MODE] ALT_HOLD aktif", flush=True)

    link.hold(NEUTRAL, 0.5)

    print("[ARM] Mengirim perintah ARM...", flush=True)

    try:

        link.arm()

        if not link.link.motors_armed():
            raise RuntimeError("ARM tidak terkonfirmasi")

    except Exception:

        print(
            "[ARM] Gagal, kembali ke MANUAL",
            flush=True
        )

        try:
            link.hold(NEUTRAL, 0.2)
            link.set_mode("MANUAL")

        except Exception as error:
            print(f"[WARNING] {error}", flush=True)

        raise

    print(
        "[ARM] Berhasil dikonfirmasi",
        flush=True
    )

    link.hold(NEUTRAL, 0.5)

    heading_offset = initialize_heading(link)

    print(
        "[SYSTEM] ALT_HOLD siap",
        flush=True
    )

    return heading_offset


# ============================================================
# REQUEST DATA KEDALAMAN
# ============================================================

def request_depth_streams(link, hz=10):

    interval_us = int(1_000_000 / hz)

    for msg_id in (74, 33, 137, 29):

        link.link.mav.command_long_send(
            link.link.target_system,
            link.link.target_component,
            511,
            0,
            msg_id,
            interval_us,
            0, 0, 0, 0, 0
        )

    print(
        f"[DEPTH] Request stream {hz} Hz dikirim",
        flush=True
    )


# ============================================================
# MEMBACA KEDALAMAN
# ============================================================

def read_depth(link):

    # VFR_HUD.alt di Pixhawk ini selalu 0 (log kolam 19 Des): pakai depth EKF (Bar30).
    msg = link.wait_message(
        "GLOBAL_POSITION_INT",
        timeout=0.001
    )

    if msg is not None:
        return -float(msg.relative_alt) / 1000.0

    return None


# ============================================================
# KIRIM MANUAL CONTROL
# ============================================================

def send_manual_control(link, x, y, z, r):

    link.set_manual_control(x, y, z, r)


# ============================================================
# HITUNG KONTROL DEPTH
# ============================================================

def calculate_depth_output(depth, target_depth, current_z):

    error = target_depth - depth

    if abs(error) <= DEPTH_TOLERANCE_M:
        target_z = 500

    else:
        magnitude = abs(error) * HEAVE_KP

        magnitude = max(
            HEAVE_MIN,
            min(HEAVE_MAX, magnitude)
        )

        magnitude = int(magnitude)

        if error > 0:
            target_z = 500 - magnitude
        else:
            target_z = 500 + magnitude

    difference = target_z - current_z

    if difference > HEAVE_SLEW_RATE:
        current_z += HEAVE_SLEW_RATE

    elif difference < -HEAVE_SLEW_RATE:
        current_z -= HEAVE_SLEW_RATE

    else:
        current_z = target_z

    return int(current_z), error, target_z


# ============================================================
# HITUNG KONTROL YAW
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
# PROGRAM MISI
# ============================================================

def def_misi(
    link,
    heading_offset,
    surge=300,
    sway=0,
    yaw=0,
    depth=50,
    waktu=3
):

    # --------------------------------------------------------
    # VALIDASI PARAMETER
    # --------------------------------------------------------

    if not -1000 <= surge <= 1000:
        raise ValueError("Surge harus antara -1000 sampai 1000")

    if not -1000 <= sway <= 1000:
        raise ValueError("Sway harus antara -1000 sampai 1000")

    if not -180 <= yaw <= 180:
        raise ValueError("Yaw relatif harus antara -180 sampai 180")

    if depth < 0:
        raise ValueError("Depth tidak boleh negatif")

    if waktu <= 0:
        raise ValueError("Waktu misi harus lebih dari 0")

    target_depth = depth / 100.0

    print("\n========== MISI DIMULAI ==========", flush=True)

    print(
        f"[MISSION] SURGE={surge}"
        f" | SWAY={sway}"
        f" | YAW TARGET={yaw:.1f} deg"
        f" | DEPTH={depth} cm"
        f" | WAKTU={waktu} s",
        flush=True
    )

    # --------------------------------------------------------
    # REQUEST SENSOR
    # --------------------------------------------------------

    request_depth_streams(link, hz=20)

    print("[MISSION] Menunggu data depth...", flush=True)

    start_wait = time.monotonic()
    depth_value = None

    while depth_value is None:

        if check_off_switch():
            send_manual_control(link, 0, 0, 500, 0)
            return False

        if not link.link.motors_armed():
            raise RuntimeError("Pixhawk berubah menjadi DISARM")

        depth_value = read_depth(link)

        if time.monotonic() - start_wait > DEPTH_START_TIMEOUT:

            send_manual_control(link, 0, 0, 500, 0)

            raise RuntimeError("Timeout membaca depth")

        time.sleep(0.01)

    print(
        f"[DEPTH] Data awal = {depth_value:.3f} m",
        flush=True
    )

    # --------------------------------------------------------
    # INISIALISASI KONTROL
    # --------------------------------------------------------

    current_z = 500

    last_depth_update = time.monotonic()
    last_control_time = 0.0
    last_log_time = 0.0
    last_yaw_print = 0.0

    mission_start = time.monotonic()
    mission_end = mission_start + waktu

    print("[MISSION] Kontrol aktif", flush=True)

    # --------------------------------------------------------
    # LOOP MISI + DEPTH HOLD
    # --------------------------------------------------------

    while True:

        if check_off_switch():

            send_manual_control(link, 0, 0, 500, 0)

            print("[MISSION] Dibatalkan oleh GPIO OFF", flush=True)

            return False

        if not link.link.motors_armed():
            raise RuntimeError("Pixhawk berubah menjadi DISARM")

        if link.link.flightmode != "ALT_HOLD":
            raise RuntimeError("Mode berubah dari ALT_HOLD")

        now = time.monotonic()

        # ----------------------------------------------------
        # BACA DEPTH
        # ----------------------------------------------------

        new_depth = read_depth(link)

        if new_depth is not None:
            depth_value = new_depth
            last_depth_update = now

        # ----------------------------------------------------
        # FAILSAFE DEPTH
        # ----------------------------------------------------

        if now - last_depth_update > DEPTH_DATA_TIMEOUT:

            send_manual_control(link, 0, 0, 500, 0)

            raise RuntimeError(
                "Data depth timeout. Semua perintah dihentikan."
            )

        # ----------------------------------------------------
        # BACA HEADING
        # ----------------------------------------------------

        heading = read_heading(link)

        if heading is None:

            send_manual_control(link, 0, 0, 500, 0)

            raise RuntimeError(
                "Data heading tidak tersedia."
            )

        relative_heading = calculate_relative_heading(
            heading,
            heading_offset
        )

        # ----------------------------------------------------
        # KONTROL DEPTH DAN HORIZONTAL
        # ----------------------------------------------------

        if now - last_control_time >= CONTROL_INTERVAL:

            current_z, depth_error, target_z = calculate_depth_output(
                depth_value,
                target_depth,
                current_z
            )

            yaw_output, yaw_error = calculate_yaw_output(
                relative_heading,
                yaw
            )

            # Selama waktu misi aktif
            if now < mission_end:

                x_output = surge
                y_output = sway

            # Setelah waktu selesai, netralkan horizontal
            else:

                x_output = 0
                y_output = 0
                yaw_output = 0

            send_manual_control(
                link,
                x_output,
                y_output,
                current_z,
                yaw_output
            )

            last_control_time = now

        # ----------------------------------------------------
        # LOG STATUS
        # ----------------------------------------------------

        if now - last_log_time >= LOG_INTERVAL:

            print(
                f"[MISSION] ACTIVE={now < mission_end}"
                f" | DEPTH={depth_value:.3f} m"
                f" | TARGET={target_depth:.3f} m"
                f" | DEPTH ERROR={depth_error:+.3f} m"
                f" | Z={current_z}"
                f" | X={x_output}"
                f" | Y={y_output}",
                flush=True
            )

            last_log_time = now

        # ----------------------------------------------------
        # LOG YAW
        # ----------------------------------------------------

        if now - last_yaw_print >= 1.0:

            print(
                f"[YAW] RAW={heading:.2f} deg"
                f" | RESET={heading_offset:.2f} deg"
                f" | CURRENT={relative_heading:+.2f} deg"
                f" | TARGET={yaw:+.2f} deg"
                f" | ERROR={yaw_error:+.2f} deg"
                f" | OUTPUT={yaw_output}",
                flush=True
            )

            last_yaw_print = now

        # ----------------------------------------------------
        # MISI SELESAI
        # ----------------------------------------------------

        if now >= mission_end:

            # Netral horizontal dan yaw, pertahankan nilai Z terakhir.
            send_manual_control(
                link,
                0,
                0,
                current_z,
                0
            )

            print(
                f"[MISSION] Selesai dalam {waktu} detik.",
                flush=True
            )

            print(
                "[MISSION] Melanjutkan ke misi berikutnya...",
                flush=True
            )

            return True

        time.sleep(0.01)


# ============================================================
# KEMBALI KE MANUAL DAN DISARM
# ============================================================

def surface_vehicle(link):
    """MANUAL: stick z naik sampai depth <= SURFACE_DONE_M atau timeout. False bila dibatalkan switch."""
    print(f"[SURFACE] Naik ke permukaan (Z={SURFACE_Z})...", flush=True)
    end = time.monotonic() + SURFACE_TIMEOUT
    depth = None
    while time.monotonic() < end:
        if check_off_switch():
            send_manual_control(link, 0, 0, 500, 0)
            print("[SURFACE] Dibatalkan oleh GPIO OFF", flush=True)
            return False
        d = read_depth(link)
        if d is not None:
            depth = d
        if depth is not None and depth <= SURFACE_DONE_M:
            print(f"[SURFACE] Sampai permukaan: depth={depth:.2f} m", flush=True)
            break
        send_manual_control(link, 0, 0, SURFACE_Z, 0)
        time.sleep(CONTROL_INTERVAL)
    else:
        print(f"[SURFACE] TIMEOUT: depth={depth}", flush=True)
    send_manual_control(link, 0, 0, 500, 0)
    return True


def disarm_vehicle(link):

    print(
        "\n=== PROSES DISARM ===",
        flush=True
    )

    if link.armed or link.link.motors_armed():

        print(
            "[SAFETY] Mengirim input netral...",
            flush=True
        )

        link.hold(NEUTRAL, 0.5)

        if link.link.flightmode != "MANUAL":

            if not link.set_mode("MANUAL"):

                raise RuntimeError(
                    "Gagal kembali ke MANUAL"
                )

        print(
            "[MODE] MANUAL aktif",
            flush=True
        )

        if not link.disarm():

            raise RuntimeError(
                "DISARM tidak terkonfirmasi"
            )

    print(
        "[DISARM] Berhasil",
        flush=True
    )

    print(
        "[SYSTEM] Siap untuk siklus berikutnya",
        flush=True
    )


# ============================================================
# PROGRAM UTAMA
# ============================================================


def main():

    link = None

    try:

        print("====================================")
        print("       AUV ALT_HOLD ONLY GPIO")
        print("====================================")

        print(
            f"[CONFIG] DEPTH TARGET = "
            f"{DEPTH_TARGET_CM} cm",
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

        # ----------------------------------------------------
        # KONFIGURASI 6 MISI
        # ----------------------------------------------------

        missions = [

            {
                "surge": 1000,
                "sway": 0,
                "yaw": -2,
                "depth": 80,
                "waktu": 10
            },

            {
                "surge": 0,
                "sway": 0,
                "yaw": 0,
                "depth": 80,
                "waktu": 2
            },

            {
                "surge": 0,
                "sway": 0,
                "yaw": 95,
                "depth": 80,                
                "waktu": 2
            },

            {
                "surge": 0,
                "sway": 0,
                "yaw": -170,
                "depth": 80,                
                "waktu": 5
            },


            {
                "surge": 900,
                "sway": 0,
                "yaw": -170,
                "depth": 80,
                "waktu": 10
            },

            {
                "surge": 0,
                "sway": 0,
                "yaw": -170,
                "depth": 0,
                "waktu": 4
            }

        ]

        total_missions = len(missions)
        cycle = 0

        # ----------------------------------------------------
        # PERULANGAN PROGRAM
        # ----------------------------------------------------

        while True:

            # Menunggu switch ARM setiap siklus
            wait_arm_switch()

            cycle += 1

            print(
                f"\n========== SIKLUS {cycle} ==========",
                flush=True
            )

            # ARM dan inisialisasi heading setiap siklus
            heading_offset = arm_vehicle(link)

            sequence_completed = True

            # ------------------------------------------------
            # MENJALANKAN 6 MISI
            # ------------------------------------------------

            for index, mission in enumerate(missions, start=1):

                print(
                    f"\n========== MISI {index}/{total_missions} ==========",
                    flush=True
                )

                mission_success = def_misi(
                    link,
                    heading_offset,
                    **mission
                )

                if not mission_success:

                    print(
                        "[SEQUENCE] Rangkaian dibatalkan oleh GPIO.",
                        flush=True
                    )

                    sequence_completed = False
                    break
            # ----------------------------------------------------
            # SELESAI MISI — KEMBALI KE MANUAL
            # TETAP ARMED, TIDAK DISARM
            # ----------------------------------------------------

            if sequence_completed:

                print(
                    f"\n[SEQUENCE] SIKLUS {cycle} SELESAI.",
                    flush=True
                )

            print("[MODE] Mengembalikan kendaraan ke MANUAL...", flush=True)

            link.hold(NEUTRAL, 0.5)

            if link.link.flightmode != "MANUAL":

                if not link.set_mode("MANUAL"):
                    raise RuntimeError("Gagal kembali ke MANUAL")

            if sequence_completed:
                surface_vehicle(link)

            print("[MODE] MANUAL aktif | STATUS: TETAP ARMED", flush=True)
            print(
                f"[SYSTEM] Siklus {cycle} selesai. "
                "Menunggu ARM berikutnya...",
                flush=True
            )

    except KeyboardInterrupt:

        print(
            "\n[EXIT] Program dihentikan oleh pengguna.",
            flush=True
        )

    finally:
        if link is not None:
            try:
                if link.link.motors_armed():
                    print(
                        "[EXIT] Program dihentikan. "
                        "Mengirim netral dan mencoba MANUAL...",
                        flush=True
                    )

                    link.hold(NEUTRAL, 0.5)

                    if link.link.flightmode != "MANUAL":
                        link.set_mode("MANUAL")

                    print(
                        "[EXIT] Kendaraan tetap ARMED. "
                        "DISARM melalui switch.",
                        flush=True
                    )

            except Exception as error:
                print(
                    f"[WARNING] {error}",
                    flush=True
                )

            link.close()

        print("[EXIT] Program selesai", flush=True)


if __name__ == "__main__":
    main()