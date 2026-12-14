
import time
from auv_autonomy.pixhawk_link import PixhawkLink, NEUTRAL

CONNECTION = "udpin:127.0.0.1:14551"

TEST_DURATION = 30.0
CONTROL_INTERVAL = 0.1


def main():
    link = None

    try:
        print("====================================")
        print("       ALT_HOLD IDLE TEST")
        print("====================================")

        link = PixhawkLink(CONNECTION, required_mode="MANUAL")

        if link.link.flightmode != "MANUAL":
            raise RuntimeError("Mode awal harus MANUAL")

        if link.link.motors_armed():
            raise RuntimeError("Kendaraan masih ARM")

        print("[STATUS] Pixhawk terhubung")
        print("[STATUS] MANUAL | DISARM")

        input(
            "\nPastikan area aman dan propeller dilepas. "
            "Tekan ENTER untuk ARM..."
        )

        # ARM dalam MANUAL
        link.arm()
        print("[ARM] Berhasil")

        # Masuk ALT_HOLD
        if not link.set_mode("ALT_HOLD"):
            raise RuntimeError("Gagal masuk ALT_HOLD")

        print("[MODE] ALT_HOLD aktif")
        print("[TEST] Tidak mengirim target depth")
        print("[TEST] Tidak mengirim target heading")
        print("[TEST] MANUAL_CONTROL netral")

        start = time.monotonic()
        last_log = 0.0

        while time.monotonic() - start < TEST_DURATION:

            if not link.link.motors_armed():
                raise RuntimeError("Pixhawk berubah menjadi DISARM")

            if link.link.flightmode != "ALT_HOLD":
                raise RuntimeError("Mode berubah dari ALT_HOLD")

            # Simulasi joystick netral QGroundControl
            link.send_neutral()

            elapsed = time.monotonic() - start

            if elapsed - last_log >= 1.0:
                print(
                    f"[ALT_HOLD IDLE] "
                    f"{elapsed:.1f}/{TEST_DURATION:.0f}s | "
                    f"ARMED={link.link.motors_armed()}",
                    flush=True
                )
                last_log = elapsed

            time.sleep(CONTROL_INTERVAL)

        print("\n[TEST] Pengujian selesai")

        # Kembali ke MANUAL
        link.send_neutral()

        if not link.set_mode("MANUAL"):
            raise RuntimeError("Gagal kembali ke MANUAL")

        print("[MODE] MANUAL aktif")

        # DISARM otomatis setelah pengujian
        link.hold(NEUTRAL, 0.5)

        if not link.disarm():
            raise RuntimeError("DISARM tidak terkonfirmasi")

        print("[DISARM] Berhasil")

    except KeyboardInterrupt:
        print("\n[EXIT] Pengujian dihentikan")

    finally:
        if link is not None:
            try:
                if link.armed:
                    link.hold(NEUTRAL, 0.5)
                    link.disarm()
            except Exception as error:
                print(f"[WARNING] {error}")

            link.close()


if __name__ == "__main__":
    main()
