
import time

from auv_autonomy.pixhawk_link import PixhawkLink, NEUTRAL


CONNECTION = "udpin:127.0.0.1:14551"

TARGET_DEPTH = 0.30
TEST_DURATION = 30.0
CONTROL_INTERVAL = 0.1
LOG_INTERVAL = 1.0


def main():
    link = None

    try:
        print("====================================")
        print("       ALT_HOLD COMBINED TEST")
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

        link.arm()

        if not link.link.motors_armed():
            raise RuntimeError("ARM tidak terkonfirmasi melalui HEARTBEAT")

        print("[ARM] Berhasil dikonfirmasi")

        heading_reference = link.get_heading(timeout=3)

        if heading_reference is None:
            raise RuntimeError("Gagal membaca heading awal")

        heading_reference %= 360.0

        print(f"[HEADING] Referensi: {heading_reference:.2f} derajat")

        if not link.set_mode("ALT_HOLD"):
            raise RuntimeError("Gagal masuk ALT_HOLD")

        print("[MODE] ALT_HOLD aktif")
        print(f"[TEST] Target depth: {TARGET_DEPTH:.2f} meter")
        print(f"[TEST] Target heading: {heading_reference:.2f} derajat")
        print("[TEST] Depth + heading dikirim bersamaan")
        print("[TEST] MANUAL_CONTROL netral")

        start = time.monotonic()
        last_log = 0.0

        while time.monotonic() - start < TEST_DURATION:

            if not link.link.motors_armed():
                raise RuntimeError("Pixhawk berubah menjadi DISARM")

            if link.link.flightmode != "ALT_HOLD":
                raise RuntimeError("Mode berubah dari ALT_HOLD")

            # Kirim kedua target secara berulang
            link.set_depth_target(TARGET_DEPTH)
            link.send_heading_target(heading_reference)

            # Pertahankan MANUAL_CONTROL netral
            link.send_neutral()

            elapsed = time.monotonic() - start

            if elapsed - last_log >= LOG_INTERVAL:
                print(
                    f"[COMBINED TEST] {elapsed:.1f}/{TEST_DURATION:.0f}s"
                    f" | DEPTH={TARGET_DEPTH:.2f}m"
                    f" | HEADING={heading_reference:.2f} deg"
                    f" | ARMED={link.link.motors_armed()}",
                    flush=True
                )
                last_log = elapsed

            time.sleep(CONTROL_INTERVAL)

        print("\n[TEST] Pengujian selesai")

        link.send_neutral()

        if not link.set_mode("MANUAL"):
            raise RuntimeError("Gagal kembali ke MANUAL")

        print("[MODE] MANUAL aktif")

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
