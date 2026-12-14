
import time
from auv_autonomy.pixhawk_link import PixhawkLink

link = None

try:
    link = PixhawkLink()

    print("\nMonitoring ATTITUDE_TARGET...")
    print("Tekan CTRL+C untuk berhenti.\n")

    while True:

        msg = link.link.recv_match(
            type="ATTITUDE_TARGET",
            blocking=True,
            timeout=2
        )

        if msg is None:
            print("ATTITUDE_TARGET belum diterima")
            continue

        print(
            f"q = {msg.q}, "
            f"body_yaw_rate = {msg.body_yaw_rate:.4f}, "
            f"type_mask = {msg.type_mask}"
        )

except KeyboardInterrupt:
    print("\nMonitoring dihentikan.")

finally:
    if link:
        link.close()
