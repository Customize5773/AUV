
import math
import subprocess
import time

from auv_autonomy.pixhawk_link import PixhawkLink, NEUTRAL

class DisarmRequested(Exception):
    pass

# ============================================================
# KONFIGURASI
# ============================================================

CONNECTION = "udpin:127.0.0.1:14551"

GPIO_CHIP = "gpiochip0"
GPIO_OFFSET = "106"

POLL_INTERVAL = 0.02
DEBOUNCE_TIME = 0.05

TARGET_DEPTH = 0.0
TARGET_HEADING_RELATIVE = 0.0

TEST_DURATION = 30.0
CONTROL_INTERVAL = 0.1
LOG_INTERVAL = 0.5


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


def check_disarm(link):
    gpio_value = read_button()

    if gpio_value == 0:
        print(
            f"[GPIO DEBUG] LOW terdeteksi pada {time.monotonic():.3f}",
            flush=True
        )

        print("\n!!! SWITCH OFF TERDETEKSI !!!", flush=True)

        if link.armed:
            print("Mengirim input netral...", flush=True)
            link.hold(NEUTRAL, 0.5)

            print("Mengirim DISARM...", flush=True)

            if not link.disarm():
                raise RuntimeError(
                    "DISARM gagal dikonfirmasi Pixhawk"
                )

            print("DISARM BERHASIL.", flush=True)

        raise DisarmRequested("Switch OFF terdeteksi")

def wait_arm_switch():
    print("\n=== MENUNGGU ARM ===", flush=True)
    print("GPIO 0 = OFF | GPIO 1 = ARM", flush=True)

    while read_button() != 0:
        time.sleep(POLL_INTERVAL)

    print("[GPIO] OFF terdeteksi. Menunggu ARM...", flush=True)

    while True:
        if read_button() == 1:
            time.sleep(0.1)

            if read_button() == 1:
                print("[GPIO] SWITCH ARM TERDETEKSI", flush=True)
                return

        time.sleep(POLL_INTERVAL)
   
# ============================================================
# MAVLINK
# ============================================================

def send_neutral(link):
    link.send_neutral()

def get_heading(link):
    msg = link.link.recv_match(
        type="ATTITUDE",
        blocking=True,
        timeout=2
    )

    if msg is None:
        raise RuntimeError("Data ATTITUDE tidak diterima")

    return math.degrees(msg.yaw) % 360.0


# ============================================================
# KONDISI KENDARAAN
# ============================================================

test_active = False
test_finished = False

heading_reference = None
test_start_time = None

last_control_time = 0
last_log_time = 0


# ============================================================
# ARM
# ============================================================

def arm_vehicle(link):
    print("\n=== ARMING ===", flush=True)

    check_disarm(link)

    if link.link.flightmode != "MANUAL":
        if not link.set_mode("MANUAL"):
            raise RuntimeError("Gagal masuk MANUAL")

    check_disarm(link)

    print("Mengirim input manual netral...", flush=True)
    link.hold(NEUTRAL, 0.5)

    check_disarm(link)

    print("Mengirim perintah ARM...", flush=True)

    if not link._arm(1):
        raise RuntimeError("ARM ditolak Pixhawk")

    link.armed = True

    print("ARM ACK diterima. Menunggu HEARTBEAT...", flush=True)

    deadline = time.monotonic() + 7.0
    armed_confirmed = False

    while time.monotonic() < deadline:
        check_disarm(link)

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
            type="HEARTBEAT",
            blocking=True,
            timeout=0.5
        )

        if msg is None:
            continue

        armed = bool(
            msg.base_mode &
            link.M.MAV_MODE_FLAG_SAFETY_ARMED
        )

        print(f"HEARTBEAT: ARMED={armed}", flush=True)

        if armed:
            armed_confirmed = True
            break

    if not armed_confirmed:
        raise RuntimeError("ARM belum terkonfirmasi")

    print("[ARM] TERKONFIRMASI", flush=True)

    check_disarm(link)

    print("[MODE] Mengubah ke ALT_HOLD...", flush=True)

    if not link.set_mode("ALT_HOLD"):
        raise RuntimeError("Gagal masuk ALT_HOLD")

    check_disarm(link)

    link.hold(NEUTRAL, 1.5)

    check_disarm(link)

    print("[ARM] BERHASIL. ALT_HOLD AKTIF.", flush=True)

# ============================================================
# UPDATE ALT_HOLD
# ============================================================

def update_stability(link):
    global test_active
    global test_finished
    global last_control_time
    global last_log_time

    now = time.monotonic()

    if int(now * 10) % 5 == 0:
        armed = link.link.motors_armed()
        print(
            f"[ARM DEBUG] t={now:.2f} | "
            f"armed={armed} | "
            f"mode={link.link.flightmode}",
            flush=True
        )

    if not test_active:
        return

    elapsed = now - test_start_time

    # Batas waktu pengujian
    if elapsed >= TEST_DURATION:
        switch_to_manual(link)
        return

    # Kirim target secara periodik
    if now - last_control_time >= CONTROL_INTERVAL:
        link.set_depth_target(TARGET_DEPTH)
        link.send_heading_target(heading_reference)

        last_control_time = now

    # Logging
    if now - last_log_time >= LOG_INTERVAL:
        print(
            f"[ALT_HOLD] "
            f"Time: {elapsed:.1f}/{TEST_DURATION:.0f}s | "
            f"Depth target: {TARGET_DEPTH:.2f} m | "
            f"Heading target: {heading_reference:.2f} deg"
        )

        last_log_time = now


# ============================================================
# KEMBALI KE MANUAL
# ============================================================

def switch_to_manual(link):
    global test_active
    global test_finished

    print("\n[TEST] Waktu pengujian selesai", flush=True)

    check_disarm(link)

    send_neutral(link)

    if not link.set_mode("MANUAL"):
        raise RuntimeError("Gagal kembali ke MANUAL")

    test_active = False
    test_finished = True

    print("[MODE] Kembali ke MANUAL", flush=True)
    print("[STATUS] Kendaraan tetap ARM", flush=True)
    print("[STATUS] Kendali manual dapat dilanjutkan", flush=True)
# ============================================================
# DISARM
# ============================================================

def run_stability_test(link):
    global test_active
    global test_finished
    global heading_reference
    global test_start_time
    global last_control_time
    global last_log_time

    print("\n=== MEMULAI ALT_HOLD STABILITY TEST ===", flush=True)

    # Ambil heading aktual sebagai referensi
    current_heading = get_heading(link)

    heading_reference = (
        current_heading + TARGET_HEADING_RELATIVE
    ) % 360.0

    print(
        f"[HEADING] Referensi: {heading_reference:.2f} deg",
        flush=True
    )

    print(
        f"[DEPTH] Target: {TARGET_DEPTH:.2f} m",
        flush=True
    )

    test_start_time = time.monotonic()
    last_control_time = 0
    last_log_time = 0

    test_active = True
    test_finished = False

    print(
        f"[TEST] Pengujian berlangsung {TEST_DURATION:.0f} detik",
        flush=True
    )

    while test_active:
        # GPIO 0 langsung meminta DISARM
        check_disarm(link)

        update_stability(link)

        time.sleep(POLL_INTERVAL)

    if not test_finished:
        raise RuntimeError("Pengujian berhenti sebelum selesai")

    print("[TEST] Pengujian selesai", flush=True)

# ============================================================
# PROGRAM UTAMA
# ============================================================
def main():
    link = None

    try:
        print("====================================")
        print("       AUV ALT_HOLD STABILITY")
        print("====================================")

        print("[MAVLINK] Menghubungkan ke Pixhawk...")

        link = PixhawkLink(CONNECTION, required_mode="MANUAL")

        print("[MAVLINK] Terhubung", flush=True)

        if link.link.flightmode != "MANUAL":
            raise RuntimeError("Mode awal harus MANUAL")

        if link.link.motors_armed():
            raise RuntimeError("Kendaraan harus DISARM")

        print("[MODE] MANUAL", flush=True)
        print("[STATUS] DISARM", flush=True)

        cycle = 0

        while True:
            cycle += 1

            print(f"\n========== SIKLUS {cycle} ==========", flush=True)

            try:
                # Menunggu GPIO 0 -> 1
                wait_arm_switch()

                # ARM dan masuk ALT_HOLD
                arm_vehicle(link)

                # Pengujian kontrol selama 30 detik
                run_stability_test(link)

                # Menunggu GPIO 0 untuk DISARM
                print("\n=== MENUNGGU DISARM ===", flush=True)
                print("Ubah GPIO menjadi 0 untuk DISARM.", flush=True)

                while True:
                    check_disarm(link)

                    send_neutral(link)
                    time.sleep(POLL_INTERVAL)

            except DisarmRequested as error:
                print(f"\n[DISARM] {error}", flush=True)
                print("[STATUS] DISARM", flush=True)
                print("[SYSTEM] Menunggu ARM berikutnya", flush=True)
                time.sleep(0.5)
                continue

    except KeyboardInterrupt:
        print("\n[EXIT] Program dihentikan", flush=True)

    finally:
        if link is not None:
            try:
                if link.armed:
                    print("[SAFETY] Mencoba DISARM...", flush=True)
                    link.hold(NEUTRAL, 0.5)
                    link.disarm()
            except Exception as error:
                print(f"[WARNING] DISARM: {error}", flush=True)

            link.close()

        print("[EXIT] Program selesai", flush=True)


if __name__ == "__main__":
    main()