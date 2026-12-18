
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

HEARTBEAT_INTERVAL = 1.0
LOG_INTERVAL = 1.0


# ============================================================
# GPIO
# ============================================================

def read_button():
    # Pin 31 HIGH = 1 (ARM); LOW = 0 (DISARM); gagal baca = 0. Kabel putus = HIGH = ARM!
    return read_switch()


def wait_arm_switch():
    print("\n=== MENUNGGU ARM ===", flush=True)
    print("Switch pin 31: HIGH (terbuka) = ARM | LOW (tertutup ke GND) = DISARM", flush=True)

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
# HEARTBEAT GCS SAJA
# ============================================================

def send_gcs_heartbeat(link):
    link.link.mav.heartbeat_send(
        link.M.MAV_TYPE_GCS,
        link.M.MAV_AUTOPILOT_INVALID,
        0,
        0,
        link.M.MAV_STATE_ACTIVE
    )


# ============================================================
# ARM DAN AKTIVASI ALT_HOLD
# ============================================================

def arm_vehicle(link):

    print("\n=== ARMING ===", flush=True)

    if link.link.flightmode != "MANUAL":
        if not link.set_mode("MANUAL"):
            raise RuntimeError("Gagal masuk MANUAL")

    link.hold(NEUTRAL, 0.5)

    print("[ARM] Mengirim perintah ARM...", flush=True)

    link.arm()

    if not link.link.motors_armed():
        raise RuntimeError("ARM tidak terkonfirmasi")

    print("[ARM] Berhasil dikonfirmasi", flush=True)

    if not link.set_mode("ALT_HOLD"):
        raise RuntimeError("Gagal masuk ALT_HOLD")

    print("[MODE] ALT_HOLD aktif", flush=True)
    print("[CONTROL] MANUAL_CONTROL tidak dikirim", flush=True)

    print("[SYSTEM] ALT_HOLD siap diuji", flush=True)


# ============================================================
# ALT_HOLD TANPA MANUAL_CONTROL
# ============================================================

def run_alt_hold(link):

    print("\n=== ALT_HOLD NO MANUAL CONTROL ===", flush=True)
    print("[CONTROL] Tidak mengirim MANUAL_CONTROL", flush=True)
    print("[CONTROL] Tidak mengirim target depth", flush=True)
    print("[CONTROL] Tidak mengirim target heading", flush=True)
    print("[CONTROL] Hanya mengirim GCS heartbeat", flush=True)

    last_heartbeat = 0.0
    last_log = 0.0

    start_time = time.monotonic()

    while True:

        if check_off_switch():
            return

        if not link.link.motors_armed():
            raise RuntimeError("Pixhawk berubah menjadi DISARM")

        if link.link.flightmode != "ALT_HOLD":
            raise RuntimeError("Mode berubah dari ALT_HOLD")

        now = time.monotonic()

        # Heartbeat GCS tanpa MANUAL_CONTROL
        if now - last_heartbeat >= HEARTBEAT_INTERVAL:
            send_gcs_heartbeat(link)
            last_heartbeat = now

        elapsed = now - start_time

        if now - last_log >= LOG_INTERVAL:
            print(
                f"[ALT_HOLD] {elapsed:.1f}s"
                f" | MODE=ALT_HOLD"
                f" | ARMED={link.link.motors_armed()}"
                f" | MANUAL_CONTROL=OFF",
                flush=True
            )

            last_log = now

        time.sleep(POLL_INTERVAL)


# ============================================================
# DISARM
# ============================================================

def disarm_vehicle(link):

    print("\n=== PROSES DISARM ===", flush=True)

    if link.armed or link.link.motors_armed():

        print("[SAFETY] Mengirim input netral...", flush=True)
        link.hold(NEUTRAL, 0.5)

        if link.link.flightmode != "MANUAL":
            if not link.set_mode("MANUAL"):
                raise RuntimeError("Gagal kembali ke MANUAL")

        print("[MODE] MANUAL aktif", flush=True)

        if not link.disarm():
            raise RuntimeError("DISARM tidak terkonfirmasi")

    print("[DISARM] Berhasil", flush=True)
    print("[SYSTEM] Siap untuk siklus berikutnya", flush=True)


# ============================================================
# PROGRAM UTAMA
# ============================================================

def main():

    link = None

    try:
        print("====================================")
        print("     AUV ALT_HOLD NO MANUAL GPIO")
        print("====================================")

        link = PixhawkLink(CONNECTION, required_mode="MANUAL", manual_control=False)

        if link.link.flightmode != "MANUAL":
            raise RuntimeError("Mode awal harus MANUAL")

        if link.link.motors_armed():
            raise RuntimeError("Kendaraan harus DISARM")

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
        print("\n[EXIT] Program dihentikan", flush=True)

    finally:

        if link is not None:
            try:
                if link.armed or link.link.motors_armed():

                    print(
                        "[SAFETY] Mengirim netral dan DISARM...",
                        flush=True
                    )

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
