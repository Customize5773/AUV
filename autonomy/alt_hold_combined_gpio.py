
import subprocess
import time

from auv_autonomy.pixhawk_link import PixhawkLink, NEUTRAL


# ============================================================
# KONFIGURASI
# ============================================================

CONNECTION = "udpin:127.0.0.1:14551"

GPIO_CHIP = "gpiochip0"
GPIO_OFFSET = "106"

POLL_INTERVAL = 0.02
DEBOUNCE_TIME = 0.10

TARGET_DEPTH = 0.30

CONTROL_INTERVAL = 0.1
LOG_INTERVAL = 1.0


# ============================================================
# GPIO
# ============================================================

def read_button():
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

    value = int(result.stdout.strip().split("=")[-1])

    if value not in (0, 1):
        raise ValueError("GPIO tidak valid")

    return value


def wait_arm_switch():
    print("\n=== MENUNGGU ARM ===", flush=True)
    print("GPIO 0 = OFF | GPIO 1 = ARM", flush=True)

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
# ARM DAN INISIALISASI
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

    # Ambil heading baru pada setiap siklus ARM
    heading_reference = link.get_heading(timeout=3)

    if heading_reference is None:
        raise RuntimeError("Gagal membaca heading")

    heading_reference %= 360.0

    print(
        f"[HEADING] Referensi baru: {heading_reference:.2f} deg",
        flush=True
    )

    if not link.set_mode("ALT_HOLD"):
        raise RuntimeError("Gagal masuk ALT_HOLD")

    print("[MODE] ALT_HOLD aktif", flush=True)

    # Beri waktu untuk transisi mode
    link.hold(NEUTRAL, 0.5)

    print("[SYSTEM] Kontrol combined siap", flush=True)

    return heading_reference


# ============================================================
# KONTROL COMBINED BERKELANJUTAN
# ============================================================

def run_combined_control(link, heading_reference):

    print("\n=== ALT_HOLD COMBINED AKTIF ===", flush=True)
    print(f"[DEPTH] Target: {TARGET_DEPTH:.2f} m", flush=True)
    print(
        f"[HEADING] Target: {heading_reference:.2f} deg",
        flush=True
    )
    print("[CONTROL] Berjalan sampai tombol OFF", flush=True)

    last_control_time = 0.0
    last_log_time = 0.0

    start_time = time.monotonic()

    while True:

        # Periksa tombol OFF
        if check_off_switch():
            return

        # Periksa status kendaraan
        if not link.link.motors_armed():
            raise RuntimeError("Pixhawk berubah menjadi DISARM")

        if link.link.flightmode != "ALT_HOLD":
            raise RuntimeError("Mode berubah dari ALT_HOLD")

        now = time.monotonic()

        # Kirim target setiap 0,1 detik
        if now - last_control_time >= CONTROL_INTERVAL:

            link.set_depth_target(TARGET_DEPTH)
            link.send_heading_target(heading_reference)
            link.send_neutral()

            last_control_time = now

        # Logging
        elapsed = now - start_time

        if now - last_log_time >= LOG_INTERVAL:
            print(
                f"[ALT_HOLD] {elapsed:.1f}s"
                f" | DEPTH={TARGET_DEPTH:.2f}m"
                f" | HEADING={heading_reference:.2f} deg"
                f" | ARMED={link.link.motors_armed()}",
                flush=True
            )

            last_log_time = now

        time.sleep(POLL_INTERVAL)


# ============================================================
# DISARM DAN KEMBALI KE MANUAL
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
        print("   AUV ALT_HOLD COMBINED CONTINUOUS")
        print("====================================")

        link = PixhawkLink(CONNECTION, required_mode="MANUAL")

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

            # Tunggu tombol ARM
            wait_arm_switch()

            # ARM dan ambil heading baru
            heading_reference = arm_vehicle(link)

            # Jalankan kontrol sampai tombol OFF
            run_combined_control(link, heading_reference)

            # Kembali MANUAL dan DISARM
            disarm_vehicle(link)

            time.sleep(0.5)

    except KeyboardInterrupt:
        print("\n[EXIT] Program dihentikan", flush=True)

    finally:

        if link is not None:
            try:
                if link.armed or link.link.motors_armed():
                    print("[SAFETY] Mengirim netral dan DISARM...", flush=True)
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
