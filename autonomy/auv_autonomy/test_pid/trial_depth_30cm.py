
import time
import subprocess
import sys

from pymavlink import mavutil

import os
import sys

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
)

from pixhawk_link import PixhawkLink

# ============================================================
# KONFIGURASI
# ============================================================

GPIO_CHIP = "gpiochip0"
GPIO_OFFSET = "106"
GPIO_POLL_INTERVAL = 0.1

# Perintah netral:
# forward = 0, yaw = 0, vertical = 500 (netral), lateral = 0
NEUTRAL = (0, 0, 500, 0)

DEPTH_TARGET = 0.30
DEPTH_HOLD_DURATION = 60.0

LOOP_PERIOD = 0.1


# ============================================================
# EXCEPTION
# ============================================================

class DisarmRequested(Exception):
    pass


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
            timeout=1
        )

        if result.returncode != 0:
            print("ERROR GPIO:", result.stderr.strip())
            return None

        value = result.stdout.strip()

        if value not in ("0", "1"):
            return None

        return int(value)

    except Exception as e:
        print("ERROR membaca GPIO:", e)
        return None


def wait_arm_switch():
    print("\nMenunggu sakelar DISARM (GPIO 0)...")

    while True:
        value = read_gpio()

        if value == 0:
            break

        time.sleep(GPIO_POLL_INTERVAL)

    print("Sakelar DISARM terdeteksi.")
    print("Menunggu sakelar ARM (GPIO 1)...")

    stable_since = None

    while True:
        value = read_gpio()

        if value == 1:
            if stable_since is None:
                stable_since = time.monotonic()

            elif time.monotonic() - stable_since >= 0.3:
                print("Sakelar ARM terdeteksi.")
                return

        else:
            stable_since = None

        time.sleep(GPIO_POLL_INTERVAL)


def check_disarm(link):
    value = read_gpio()

    if value is None:
        return

    if value == 0:
        print("\nDISARM diminta melalui GPIO.")

        try:
            link.send(NEUTRAL, period=0.5)
        except Exception:
            pass

        try:
            link.disarm()
        finally:
            raise DisarmRequested


# ============================================================
# MODE PIXHAWK
# ============================================================

def wait_mode(link, mode, timeout=5.0):
    print(f"Mengubah mode ke {mode}...")

    link.link.set_mode(mode)

    start = time.monotonic()

    while time.monotonic() - start < timeout:
        heartbeat = link.link.recv_match(
            type="HEARTBEAT",
            blocking=True,
            timeout=1
        )

        if heartbeat is None:
            continue

        current_mode = mavutil.mode_string_v10(heartbeat)

        if current_mode == mode:
            print(f"Mode berhasil: {mode}")
            return True

    raise RuntimeError(f"Gagal berpindah ke mode {mode}")


# ============================================================
# ARM PIXHAWK
# ============================================================

def arm_vehicle(link):
    check_disarm(link)

    # Pastikan MANUAL sebelum ARM
    wait_mode(link, "MANUAL")

    link.send(NEUTRAL, period=1.0)

    print("Mengirim perintah ARM...")
    link._arm(1)
    link.armed = True

    print("Menunggu konfirmasi ARM dari HEARTBEAT...")

    start = time.monotonic()

    while time.monotonic() - start < 10.0:
        heartbeat = link.link.recv_match(
            type="HEARTBEAT",
            blocking=True,
            timeout=1
        )

        if heartbeat is None:
            continue

        armed = bool(
            heartbeat.base_mode
            & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED
        )

        if armed:
            print("Pixhawk berhasil ARM.")
            break

    else:
        raise RuntimeError("Pixhawk tidak mengonfirmasi status ARM.")

    check_disarm(link)

    # Masuk ALT_HOLD setelah ARM terkonfirmasi
    wait_mode(link, "ALT_HOLD")

    link.send(NEUTRAL, period=1.5)

    print("Kendaraan siap mempertahankan kedalaman.")


# ============================================================
# TAHAN DEPTH 30 CM
# ============================================================

def hold_depth_30cm(link):
    print("\n====================================")
    print("       DEPTH HOLD DIMULAI")
    print("====================================")
    print(f"Target depth : {DEPTH_TARGET:.2f} meter")
    print(f"Durasi       : {DEPTH_HOLD_DURATION:.0f} detik")
    print("Gerakan      : DIAM DI TEMPAT")
    print("Mode         : ALT_HOLD")
    print("====================================\n")

    start = time.monotonic()
    next_print = start

    while True:
        check_disarm(link)

        elapsed = time.monotonic() - start
        remaining = DEPTH_HOLD_DURATION - elapsed

        if remaining <= 0:
            break

        # Kirim target depth secara berkala
        link.set_depth_target(DEPTH_TARGET)

        # Tidak memberikan perintah gerak horizontal maupun yaw
        link.send(NEUTRAL, period=LOOP_PERIOD)

        now = time.monotonic()

        if now >= next_print:
            print(
                f"Depth target: {DEPTH_TARGET:.2f} m | "
                f"Waktu tersisa: {remaining:.1f} detik"
            )
            next_print = now + 1.0

    print("\nWaktu 60 detik selesai.")


# ============================================================
# MENUNGGU DISARM DALAM MODE MANUAL
# ============================================================

def wait_manual_disarm(link):
    print("\n====================================")
    print("       MODE MANUAL AKTIF")
    print("====================================")
    print("Kontrol kedalaman otomatis berhenti.")
    print("Program menunggu sakelar DISARM.")
    print("====================================\n")

    while True:
        check_disarm(link)

        # Menjaga input netral selama menunggu DISARM
        link.send(NEUTRAL, period=LOOP_PERIOD)


# ============================================================
# MAIN
# ============================================================

def main():
    link = None

    try:
        print("Menghubungkan ke Pixhawk...")

        link = PixhawkLink()

        print("Koneksi Pixhawk berhasil.")

        cycle = 0

        while True:
            cycle += 1

            print("\n")
            print("====================================")
            print(f"          SIKLUS ARM KE-{cycle}")
            print("====================================")

            try:
                wait_arm_switch()

                arm_vehicle(link)

                # Mulai mempertahankan depth 30 cm selama 60 detik
                hold_depth_30cm(link)

                check_disarm(link)

                # Setelah 60 detik, pindah ke MANUAL
                wait_mode(link, "MANUAL")

                # Menunggu sakelar DISARM
                wait_manual_disarm(link)

            except DisarmRequested:
                print("\nSiklus selesai karena DISARM.")
                time.sleep(0.5)
                continue

    except KeyboardInterrupt:
        print("\nProgram dihentikan oleh pengguna.")

    except Exception as e:
        print(f"\nERROR: {e}")

    finally:
        if link is not None:
            print("Menutup koneksi Pixhawk...")

            try:
                link.send(NEUTRAL, period=0.5)
            except Exception:
                pass

            try:
                link.disarm()
            except Exception:
                pass

            try:
                link.close()
            except Exception:
                pass

        print("Program selesai.")


if __name__ == "__main__":
    main()
