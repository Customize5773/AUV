
import time
from auv_autonomy.pixhawk_link import PixhawkLink

link = None

heading = None
relative_alt = None
vfr_alt = None

last_print = 0

try:
    print("Menghubungkan ke Pixhawk...")
    link = PixhawkLink()

    print("\n=== MONITORING TELEMETRY ===")
    print("Tekan CTRL+C untuk berhenti.\n")

    while True:

        msg = link.link.recv_match(
            type=[
                "ATTITUDE",
                "GLOBAL_POSITION_INT",
                "VFR_HUD"
            ],
            blocking=True,
            timeout=1
        )

        if msg:

            msg_type = msg.get_type()

            if msg_type == "ATTITUDE":
                heading = (
                    __import__("math").degrees(msg.yaw) % 360
                )

            elif msg_type == "GLOBAL_POSITION_INT":
                relative_alt = msg.relative_alt / 1000.0

            elif msg_type == "VFR_HUD":
                vfr_alt = msg.alt

        now = time.monotonic()

        if now - last_print >= 1:

            print("\n------------------------------")

            if heading is not None:
                print(f"Heading aktual : {heading:.2f} deg")
            else:
                print("Heading aktual : Belum tersedia")

            if relative_alt is not None:
                print(
                    f"Relative alt   : {relative_alt:.3f} m"
                )
                print(
                    f"Depth kandidat : {-relative_alt:.3f} m"
                )
            else:
                print("Relative alt   : Belum tersedia")

            if vfr_alt is not None:
                print(
                    f"VFR altitude   : {vfr_alt:.3f} m"
                )
            else:
                print("VFR altitude   : Belum tersedia")

            last_print = now

except KeyboardInterrupt:
    print("\nMonitoring dihentikan.")

finally:
    if link:
        link.close()
