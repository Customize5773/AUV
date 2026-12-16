
import time

from auv_autonomy.pixhawk_link import PixhawkLink

link = PixhawkLink(
    "udpin:127.0.0.1:14551", required_mode="MANUAL"
)

try:
    while True:

        status = link.heartbeat_status()

        print(
            f"HEARTBEAT={status['received']} | "
            f"AGE={status['age']:.2f}s | "
            f"ARMED={status['armed']} | "
            f"MODE={status['mode']}",
            flush=True
        )

        time.sleep(1)

except KeyboardInterrupt:
    pass

finally:
    link.close()
