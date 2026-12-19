
import time

from auv_autonomy.pixhawk_link import PixhawkLink, NEUTRAL
from auv_autonomy.arm_switch import read_switch


# ============================================================
# KONFIGURASI
# ============================================================

CONNECTION = "udpin:127.0.0.1:14551"

POLL_INTERVAL = 0.02
DEBOUNCE_TIME = 0.10

CONTROL_INTERVAL = 0.1
LOG_INTERVAL = 1.0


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
                print("[GPIO] SWITCH ARM TERDETEKSI", flush=True)
                return

        time.sleep(POLL_INTERVAL)


def check_off_switch():

    if read_button() == 0:
        print("\n[GPIO] SWITCH OFF TERDETEKSI", flush=True)
        return True

    return False


# ============================================================
# ARM DAN AKTIVASI ALT_HOLD
# ============================================================

def arm_vehicle(link):

    print("\n=== ARMING ===", flush=True)

    # 1. Masuk ALT_HOLD sebelum ARM
    if link.link.flightmode != "ALT_HOLD":

        if not link.set_mode("ALT_HOLD"):
            raise RuntimeError("Gagal masuk ALT_HOLD")

    print("[MODE] ALT_HOLD aktif", flush=True)

    # 2. Input netral sebelum ARM
    link.hold(NEUTRAL, 0.5)

    # 3. ARM
    print("[ARM] Mengirim perintah ARM...", flush=True)

    try:

        link.arm()

        if not link.link.motors_armed():
            raise RuntimeError("ARM tidak terkonfirmasi")

    except Exception:

        print("[ARM] Gagal, kembali ke MANUAL", flush=True)

        try:
            link.hold(NEUTRAL, 0.2)
            link.set_mode("MANUAL")

        except Exception as error:
            print(f"[WARNING] {error}", flush=True)

        raise

    print("[ARM] Berhasil dikonfirmasi", flush=True)

    # 4. Input netral setelah ARM
    link.hold(NEUTRAL, 0.5)

    print("[SYSTEM] ALT_HOLD siap", flush=True)


# ============================================================
# ALT_HOLD BERKELANJUTAN
# ============================================================


def run_alt_hold(link):

    print("\n=== ALT_HOLD AKTIF ===", flush=True)
    print("[CONTROL] Input netral", flush=True)
    print("[CONTROL] Berjalan sampai tombol OFF", flush=True)

    last_control_time = 0.0
    last_log_time = 0.0

    start_time = time.monotonic()

    while True:

        if check_off_switch():
            return

        if not link.link.motors_armed():
            raise RuntimeError(
                "Pixhawk berubah menjadi DISARM"
            )

        if link.link.flightmode != "ALT_HOLD":
            raise RuntimeError(
                "Mode berubah dari ALT_HOLD"
            )

        now = time.monotonic()

        if now - last_control_time >= CONTROL_INTERVAL:
            link.send_neutral()
            last_control_time = now

        elapsed = now - start_time

        if now - last_log_time >= LOG_INTERVAL:

            print(
                f"[ALT_HOLD] {elapsed:.1f}s"
                f" | MODE=ALT_HOLD"
                f" | ARMED={link.link.motors_armed()}",
                flush=True
            )

            last_log_time = now

        time.sleep(POLL_INTERVAL)

# ============================================================
# KEMBALI KE MANUAL DAN DISARM
# ============================================================

def disarm_vehicle(link):

    print("\n=== PROSES DISARM ===", flush=True)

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

        print("[MODE] MANUAL aktif", flush=True)

        if not link.disarm():
            raise RuntimeError(
                "DISARM tidak terkonfirmasi"
            )

    print("[DISARM] Berhasil", flush=True)
    print("[SYSTEM] Siap untuk siklus berikutnya", flush=True)


# ============================================================
# PROGRAM UTAMA
# ============================================================

def main():

    link = None

    try:

        print("====================================")
        print("       AUV ALT_HOLD ONLY GPIO")
        print("====================================")

        link = PixhawkLink(
            CONNECTION,
            required_mode="MANUAL"
        )

        if link.link.flightmode != "MANUAL":
            raise RuntimeError(
                "Mode awal harus MANUAL"
            )

        if link.link.motors_armed():
            raise RuntimeError(
                "Kendaraan harus DISARM"
            )

        print("[MAVLINK] Pixhawk terhubung", flush=True)
        print("[STATUS] MANUAL | DISARM", flush=True)

        cycle = 0

        while True:

            cycle += 1

            print(
                f"\n========== SIKLUS {cycle} ==========",
                flush=True
            )

            wait_arm_switch()

            arm_vehicle(link)

            run_alt_hold(link)

            disarm_vehicle(link)

            time.sleep(0.5)

    except KeyboardInterrupt:

        print(
            "\n[EXIT] Program dihentikan",
            flush=True
        )

    finally:

        if link is not None:

            try:

                if (
                    link.armed
                    or link.link.motors_armed()
                ):

                    print(
                        "[SAFETY] Mengirim netral dan DISARM...",
                        flush=True
                    )

                    link.hold(NEUTRAL, 0.5)

                    if link.link.flightmode != "MANUAL":
                        link.set_mode("MANUAL")

                    link.disarm()

            except Exception as error:

                print(
                    f"[WARNING] {error}",
                    flush=True
                )

            link.close()

        print(
            "[EXIT] Program selesai",
            flush=True
        )


if __name__ == "__main__":
    main()
