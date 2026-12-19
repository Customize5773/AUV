
import subprocess
import time

from auv_autonomy.pixhawk_link import PixhawkLink, NEUTRAL
from auv_autonomy.arm_switch import read_switch


# ============================================================
# KONFIGURASI
# ============================================================

CONNECTION = "udpin:127.0.0.1:14551"

GPIO_CHIP = "gpiochip0"
GPIO_OFFSET = "106"

POLL_INTERVAL = 0.02
DEBOUNCE_TIME = 0.10

TARGET_DEPTH = 0.15

CONTROL_INTERVAL = 0.1
LOG_INTERVAL = 1.0

HEARTBEAT_TIMEOUT = 2.0


# ============================================================
# GPIO
# ============================================================

def read_button():
    # Pin 31 HIGH = 1 (ARM); LOW = 0 (DISARM); gagal baca = 0. Kabel putus = HIGH = ARM!
    return read_switch()


def wait_arm_switch(link):

    print("\n=== MENUNGGU ARM ===", flush=True)
    print("Switch pin 31: HIGH (terbuka) = ARM | LOW (tertutup ke GND) = DISARM", flush=True)

    while read_button() != 0:

        check_heartbeat(link)

        time.sleep(POLL_INTERVAL)

    print("[GPIO] OFF terdeteksi. Menunggu ARM...", flush=True)

    while True:

        check_heartbeat(link)

        if read_button() == 1:

            time.sleep(DEBOUNCE_TIME)

            check_heartbeat(link)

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
# PEMERIKSAAN HEARTBEAT
# ============================================================

def check_heartbeat(link):

    status = link.heartbeat_status()

    if not status["received"]:

        raise RuntimeError(
            f"HEARTBEAT PIXHAWK HILANG "
            f"(AGE={status['age']:.2f}s)"
        )

    return status


def check_vehicle_status(link, required_mode=None, require_armed=False):

    status = check_heartbeat(link)

    if require_armed and not status["armed"]:

        raise RuntimeError(
            "Pixhawk berubah menjadi DISARM"
        )

    if required_mode is not None:

        if status["mode"] != required_mode:

            raise RuntimeError(
                f"Mode berubah: {status['mode']}, "
                f"seharusnya {required_mode}"
            )

    return status


# ============================================================
# ARM DAN INISIALISASI
# ============================================================

def arm_vehicle(link):

    print("\n=== ARMING ===", flush=True)

    check_vehicle_status(link, required_mode="MANUAL")

    link.hold(NEUTRAL, 0.5)

    print("[ARM] Mengirim perintah ARM...", flush=True)

    link.arm()

    status = check_vehicle_status(
        link,
        required_mode="MANUAL",
        require_armed=True
    )

    print("[ARM] Berhasil dikonfirmasi", flush=True)

    # Heading baru setiap siklus ARM.
    heading_reference = link.get_heading(timeout=3)

    heading_reference %= 360.0

    print(
        f"[HEADING] Referensi baru: "
        f"{heading_reference:.2f} deg",
        flush=True
    )

    if not link.set_mode("ALT_HOLD"):

        raise RuntimeError(
            "Gagal masuk ALT_HOLD"
        )

    check_vehicle_status(
        link,
        required_mode="ALT_HOLD",
        require_armed=True
    )

    print("[MODE] ALT_HOLD aktif", flush=True)

    link.hold(NEUTRAL, 0.5)

    check_vehicle_status(
        link,
        required_mode="ALT_HOLD",
        require_armed=True
    )

    print(
        "[SYSTEM] Kontrol combined siap",
        flush=True
    )

    return heading_reference


# ============================================================
# KONTROL COMBINED BERKELANJUTAN
# ============================================================

def run_combined_control(link, heading_reference):

    print(
        "\n=== ALT_HOLD COMBINED AKTIF ===",
        flush=True
    )

    print(
        f"[DEPTH] Target: {TARGET_DEPTH:.2f} m",
        flush=True
    )

    print(
        f"[HEADING] Target: {heading_reference:.2f} deg",
        flush=True
    )

    print(
        "[CONTROL] Berjalan sampai tombol OFF",
        flush=True
    )

    last_control_time = 0.0
    last_log_time = 0.0

    start_time = time.monotonic()

    while True:

        # Periksa tombol OFF.
        if check_off_switch():
            return

        # Periksa HEARTBEAT, ARM, dan mode.
        status = check_vehicle_status(
            link,
            required_mode="ALT_HOLD",
            require_armed=True
        )

        now = time.monotonic()

        # Kirim target setiap 0,1 detik.
        if now - last_control_time >= CONTROL_INTERVAL:

            link.set_depth_target(TARGET_DEPTH)

            link.send_heading_target(
                heading_reference
            )

            link.send_neutral()

            last_control_time = now

        # Logging.
        elapsed = now - start_time

        if now - last_log_time >= LOG_INTERVAL:

            print(
                f"[ALT_HOLD] {elapsed:.1f}s"
                f" | DEPTH={TARGET_DEPTH:.2f}m"
                f" | HEADING={heading_reference:.2f} deg"
                f" | ARMED={status['armed']}"
                f" | MODE={status['mode']}"
                f" | HB={status['age']:.2f}s",
                flush=True
            )

            last_log_time = now

        time.sleep(POLL_INTERVAL)


# ============================================================
# DISARM DAN KEMBALI KE MANUAL
# ============================================================

def disarm_vehicle(link):

    print("\n=== PROSES DISARM ===", flush=True)

    if link.armed:

        print(
            "[SAFETY] Mengirim input netral...",
            flush=True
        )

        link.hold(NEUTRAL, 0.5)

        status = check_heartbeat(link)

        if status["mode"] != "MANUAL":

            if not link.set_mode("MANUAL"):

                raise RuntimeError(
                    "Gagal kembali ke MANUAL"
                )

        print("[MODE] MANUAL aktif", flush=True)

        if not link.disarm():

            raise RuntimeError(
                "DISARM tidak terkonfirmasi"
            )

    print("[DISARM] Berhasil", flush=True)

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
        print("   AUV ALT_HOLD COMBINED CONTINUOUS")
        print("====================================")

        link = PixhawkLink(CONNECTION, required_mode="MANUAL")

        status = check_heartbeat(link)

        if status["mode"] != "MANUAL":

            raise RuntimeError(
                "Mode awal harus MANUAL"
            )

        if status["armed"]:

            raise RuntimeError(
                "Kendaraan harus DISARM"
            )

        print(
            "[MAVLINK] Pixhawk terhubung",
            flush=True
        )

        print(
            "[STATUS] MANUAL | DISARM",
            flush=True
        )

        cycle = 0

        while True:

            check_heartbeat(link)

            cycle += 1

            print(
                f"\n========== SIKLUS {cycle} ==========",
                flush=True
            )

            # Tunggu tombol ARM.
            wait_arm_switch(link)

            # ARM dan ambil heading baru.
            heading_reference = arm_vehicle(link)

            # Jalankan kontrol sampai tombol OFF.
            run_combined_control(
                link,
                heading_reference
            )

            # Kembali MANUAL dan DISARM.
            disarm_vehicle(link)

            time.sleep(0.5)

    except KeyboardInterrupt:

        print(
            "\n[EXIT] Program dihentikan",
            flush=True
        )

    except Exception as error:

        print(
            f"\n[ERROR] {error}",
            flush=True
        )

    finally:

        if link is not None:

            try:

                status = link.heartbeat_status()

                if status["received"] and status["armed"]:

                    print(
                        "[SAFETY] Mengirim netral dan DISARM...",
                        flush=True
                    )

                    link.hold(NEUTRAL, 0.5)

                    if link.heartbeat_status()["received"]:

                        if link.mode != "MANUAL":
                            link.set_mode("MANUAL")

                        link.disarm()

                elif status["armed"]:

                    print(
                        "[WARNING] HEARTBEAT hilang. "
                        "Tidak dapat memastikan kondisi Pixhawk. "
                        "Gunakan pengamanan fisik.",
                        flush=True
                    )

            except Exception as error:

                print(
                    f"[WARNING] {error}",
                    flush=True
                )

            finally:

                link.close()

        print(
            "[EXIT] Program selesai",
            flush=True
        )


if __name__ == "__main__":
    main()
