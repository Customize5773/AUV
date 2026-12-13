
import time
import select
import sys
import subprocess

from pymavlink import mavutil
from pixhawk_link import PixhawkLink


# ============================================================
# KONFIGURASI
# ============================================================

GPIO_CHIP = "gpiochip0"
GPIO_OFFSET = "106"
GPIO_POLL_INTERVAL = 0.1

MAX_STICK = 300
NEUTRAL = (0, 0, 500, 0)

DEPTH_TARGET = 0.10
SURFACE_TARGET = 0.00

FORWARD_SPEED = 0.10

TARGET_HEADING = 10.0
HEADING_TOLERANCE = 3.0

LOOP_PERIOD = 0.1
TURN_TIMEOUT = 45.0


# ============================================================
# EXCEPTION
# ============================================================

class DisarmRequested(Exception):
    pass


# ============================================================
# MANUAL CONTROL
# ============================================================

def stick(forward=0., lateral=0., yaw=0., vertical=0., limit=MAX_STICK):

    def convert(value):
        return int(max(-limit, min(limit, round(value * 1000))))

    want = {
        "lateral": lateral,
        "yaw": yaw
    }

    return (
        convert(forward),
        convert(want['yaw']),
        500 + convert(vertical) // 2,
        convert(want['lateral'])
    )


# ============================================================
# GPIO
# ============================================================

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
            check=True,
            timeout=1
        )

        value = int(
            result.stdout.strip().split("=")[-1]
        )

        if value not in (0, 1):
            raise ValueError("Nilai GPIO tidak valid")

        return value

    except Exception as error:

        raise RuntimeError(
            f"Gagal membaca GPIO: {error}"
        )


def check_disarm(link):

    value = read_gpio()

    if value == 0:

        print(
            "\n!!! SWITCH OFF TERDETEKSI !!!",
            flush=True
        )

        if link.armed:

            print(
                "Mengirim input netral...",
                flush=True
            )

            link.send(NEUTRAL, period=0.1)

            print(
                "Mengirim DISARM...",
                flush=True
            )

            if link.disarm():

                print(
                    "DISARM BERHASIL.",
                    flush=True
                )

            else:

                print(
                    "PERINGATAN: DISARM belum terkonfirmasi.",
                    flush=True
                )

        raise DisarmRequested(
            "Switch OFF terdeteksi"
        )


def wait_arm_switch():

    print(
        "\n=== MENUNGGU ARM ===",
        flush=True
    )

    print(
        "Hubungkan switch ke GND terlebih dahulu.",
        flush=True
    )

    print(
        "GPIO 0 = SIAP | GPIO 1 = ARM",
        flush=True
    )

    while read_gpio() != 0:
        time.sleep(GPIO_POLL_INTERVAL)

    print(
        "GPIO 0 terdeteksi. Lepaskan switch dari GND untuk ARM.",
        flush=True
    )

    while True:

        if read_gpio() == 1:

            time.sleep(0.1)

            if read_gpio() == 1:

                print(
                    "\nSWITCH ARM TERDETEKSI.",
                    flush=True
                )

                return

        time.sleep(GPIO_POLL_INTERVAL)


# ============================================================
# TERMINAL
# ============================================================

def wait_terminal_command(command):

    print(
        f"\nKetik '{command}' lalu Enter: ",
        end="",
        flush=True
    )

    while True:

        ready, _, _ = select.select(
            [sys.stdin],
            [],
            [],
            0.1
        )

        if ready:

            value = sys.stdin.readline().strip().lower()

            if value == command:

                print(
                    f"\nPERINTAH {command.upper()} DITERIMA.",
                    flush=True
                )

                return

            print(
                f"Input tidak valid. Ketik '{command}'.",
                flush=True
            )


# ============================================================
# MAVLINK
# ============================================================

def heading_error(target, current):

    return (
        target - current + 180
    ) % 360 - 180


def wait_mode(link, mode, timeout=5):

    link.link.set_mode(mode)

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:

        hb = link.link.recv_match(
            type='HEARTBEAT',
            blocking=True,
            timeout=0.5
        )

        if hb:

            current_mode = mavutil.mode_string_v10(hb)

            if current_mode == mode:

                print(
                    f"MODE AKTIF: {mode}",
                    flush=True
                )

                return

    raise RuntimeError(
        f"Gagal mengubah mode ke {mode}"
    )


def relative_heading(link, heading_offset):

    absolute = link.get_heading(timeout=1)

    return (
        absolute - heading_offset + 180
    ) % 360 - 180


# ============================================================
# ARM VEHICLE
# ============================================================

def arm_vehicle(link):

    print(
        "\n=== ARMING ===",
        flush=True
    )

    check_disarm(link)

    wait_mode(link, "MANUAL")

    check_disarm(link)

    print(
        "Mengirim input manual netral...",
        flush=True
    )

    link.send(NEUTRAL, period=0.5)

    check_disarm(link)

    print(
        "Mengirim perintah ARM...",
        flush=True
    )

    if not link._arm(1):

        raise RuntimeError(
            "ARM ditolak Pixhawk"
        )

    # ACK diterima. Status ini digunakan agar
    # finally tetap mencoba DISARM bila konfirmasi gagal.
    link.armed = True

    print(
        "ARM ACK diterima. Menunggu HEARTBEAT...",
        flush=True
    )

    deadline = time.monotonic() + 7.0
    armed_confirmed = False

    while time.monotonic() < deadline:

        # Periksa switch sebelum mengirim input.
        check_disarm(link)

        # Jangan gunakan link.send() di sini.
        # Fungsi send() membaca pesan MAVLink dan dapat
        # mengambil HEARTBEAT sebelum diperiksa.

        link.link.mav.heartbeat_send(
            link.M.MAV_TYPE_GCS,
            link.M.MAV_AUTOPILOT_INVALID,
            0, 0, 0
        )

        link.link.mav.manual_control_send(
            link.link.target_system,
            *NEUTRAL,
            0
        )

        msg = link.link.recv_match(
            type='HEARTBEAT',
            blocking=True,
            timeout=0.5
        )

        if msg is None:
            continue

        armed = bool(
            msg.base_mode &
            link.M.MAV_MODE_FLAG_SAFETY_ARMED
        )

        print(
            f"HEARTBEAT: base_mode={msg.base_mode} | "
            f"ARMED={armed}",
            flush=True
        )

        if armed:

            armed_confirmed = True

            break

    if not armed_confirmed:

        raise RuntimeError(
            "ARM ACK diterima, tetapi HEARTBEAT belum menunjukkan ARMED"
        )

    print(
        "STATUS ARM: TERKONFIRMASI",
        flush=True
    )

    check_disarm(link)

    print(
        "Mengubah mode ke ALT_HOLD...",
        flush=True
    )

    wait_mode(link, "ALT_HOLD")

    check_disarm(link)

    link.send(NEUTRAL, period=1.5)

    check_disarm(link)

    print(
        "ARM BERHASIL. MODE ALT_HOLD AKTIF.",
        flush=True
    )


# ============================================================
# UPDATE CONTROL
# ============================================================

def update_control(
    link,
    target_absolute,
    depth_target,
    movement
):

    # Prioritas utama: periksa GPIO.
    check_disarm(link)

    link.send_heading_target(target_absolute)

    link.set_depth_target(depth_target)

    link.send(
        movement,
        period=LOOP_PERIOD
    )


# ============================================================
# HOLD STAGE
# ============================================================

def hold_stage(
    link,
    target_absolute,
    depth_target,
    movement,
    duration,
    label
):

    print(
        f"\n{label}",
        flush=True
    )

    deadline = time.monotonic() + duration

    while time.monotonic() < deadline:

        update_control(
            link,
            target_absolute,
            depth_target,
            movement
        )


# ============================================================
# WAIT DISARM
# ============================================================

def wait_disarm_control(link, target_heading):

    print(
        "\n=== MENUNGGU DISARM ===",
        flush=True
    )

    print(
        "Hubungkan switch ke GND untuk DISARM.",
        flush=True
    )

    while True:

        check_disarm(link)

        link.send_heading_target(target_heading)

        link.set_depth_target(SURFACE_TARGET)

        link.send(
            NEUTRAL,
            period=LOOP_PERIOD
        )

        ready, _, _ = select.select(
            [sys.stdin],
            [],
            [],
            0
        )

        if ready:

            command = sys.stdin.readline().strip().lower()

            if command == "disarm":

                print(
                    "\nPERINTAH DISARM DITERIMA.",
                    flush=True
                )

                if link.armed:

                    link.send(NEUTRAL, period=0.1)

                    if not link.disarm():

                        raise RuntimeError(
                            "DISARM melalui terminal gagal"
                        )

                raise DisarmRequested(
                    "DISARM melalui terminal"
                )

        time.sleep(GPIO_POLL_INTERVAL)


# ============================================================
# MAIN
# ============================================================

def main():

    link = None

    try:

        # ----------------------------------------------------
        # KONEKSI PIXHAWK
        # ----------------------------------------------------

        print(
            "Menghubungkan ke Pixhawk...",
            flush=True
        )

        link = PixhawkLink()

        print(
            "ROV SIAP.",
            flush=True
        )

        # ----------------------------------------------------
        # HEADING ZERO
        # ----------------------------------------------------

        print(
            "\n=== HEADING ZERO ===",
            flush=True
        )

        heading_offset = link.get_heading()

        print(
            f"HEADING ZERO BERHASIL: {heading_offset:.1f}°",
            flush=True
        )

        target_heading = heading_offset % 360

        # ----------------------------------------------------
        # ARM
        # ----------------------------------------------------

        print(
            "\n=== KONFIRMASI ARM ===",
            flush=True
        )

        print(
            "Pastikan ROV aman dan kill switch siap.",
            flush=True
        )

        wait_arm_switch()

        arm_vehicle(link)

        # ----------------------------------------------------
        # TAHAP 1: MAJU 2 DETIK
        # ----------------------------------------------------

        print(
            "\nTAHAP 1: MAJU 2 DETIK",
            flush=True
        )

        print(
            "Heading: 0° | Depth: 10 cm | Speed: 100",
            flush=True
        )

        forward = stick(
            forward=FORWARD_SPEED
        )

        hold_stage(
            link,
            target_heading,
            DEPTH_TARGET,
            forward,
            2.0,
            "TAHAP 1 BERJALAN"
        )

        # ----------------------------------------------------
        # TAHAP 2: HEADING 10 DERAJAT
        # ----------------------------------------------------

        print(
            "\nTAHAP 2: MENUJU HEADING 10°",
            flush=True
        )

        target_heading = (
            heading_offset + TARGET_HEADING
        ) % 360

        turn_start = time.monotonic()
        stable_since = None

        while True:

            check_disarm(link)

            current = relative_heading(
                link,
                heading_offset
            )

            error = heading_error(
                TARGET_HEADING,
                current
            )

            update_control(
                link,
                target_heading,
                DEPTH_TARGET,
                NEUTRAL
            )

            print(
                f"\rHeading: {current:7.2f}° | "
                f"Target: {TARGET_HEADING:.2f}° | "
                f"Error: {error:+6.2f}°",
                end="",
                flush=True
            )

            if abs(error) <= HEADING_TOLERANCE:

                if stable_since is None:

                    stable_since = time.monotonic()

                elif time.monotonic() - stable_since >= 1.5:

                    break

            else:

                stable_since = None

            if time.monotonic() - turn_start > TURN_TIMEOUT:

                raise RuntimeError(
                    "Timeout saat mencapai heading 10°"
                )

        print(
            "\nHEADING 10° TERCAPAI.",
            flush=True
        )

        # ----------------------------------------------------
        # TAHAP 3: DIAM 2 DETIK
        # ----------------------------------------------------

        hold_stage(
            link,
            target_heading,
            DEPTH_TARGET,
            NEUTRAL,
            2.0,
            "TAHAP 3: DIAM 2 DETIK"
        )

        # ----------------------------------------------------
        # TAHAP 4: MAJU 1 DETIK
        # ----------------------------------------------------

        hold_stage(
            link,
            target_heading,
            DEPTH_TARGET,
            forward,
            1.0,
            "TAHAP 4: MAJU 1 DETIK"
        )

        # ----------------------------------------------------
        # TAHAP 5: TARGET PERMUKAAN
        # ----------------------------------------------------

        print(
            "\nTAHAP 5: STOP DAN TARGET DEPTH 0 CM",
            flush=True
        )

        print(
            "ROV tetap mempertahankan heading.",
            flush=True
        )

        # ----------------------------------------------------
        # MENUNGGU DISARM
        # ----------------------------------------------------

        print(
            "\n================================",
            flush=True
        )

        print(
            "MISI SELESAI.",
            flush=True
        )

        print(
            "ROV TETAP ARM.",
            flush=True
        )

        print(
            "Target depth: 0 cm.",
            flush=True
        )

        print(
            "================================",
            flush=True
        )

        wait_disarm_control(
            link,
            target_heading
        )

    except DisarmRequested as error:

        print(
            f"\nMISI DIHENTIKAN: {error}",
            flush=True
        )

    except KeyboardInterrupt:

        print(
            "\nPROGRAM DIHENTIKAN OPERATOR.",
            flush=True
        )

    except Exception as error:

        print(
            f"\nKESALAHAN: {error}",
            flush=True
        )

    finally:

        if link is not None:

            try:

                if link.armed:

                    print(
                        "Mencoba input netral dan DISARM...",
                        flush=True
                    )

                    link.send(
                        NEUTRAL,
                        period=0.1
                    )

                    link.disarm()

            except Exception as error:

                print(
                    f"PERINGATAN: {error}",
                    flush=True
                )

            try:

                link.close()

            except Exception as error:

                print(
                    f"PERINGATAN CLOSE: {error}",
                    flush=True
                )

        print(
            "\nPROGRAM SELESAI.",
            flush=True
        )


if __name__ == "__main__":
    main()
