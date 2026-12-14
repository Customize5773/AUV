
import time
from auv_autonomy.pixhawk_link import PixhawkLink

link = None

try:
    link = PixhawkLink()

    heading_target = 90.0
    depth_target = 0.3

    print("\n=== TEST HEADING TARGET ===")

    link.send_heading_target(heading_target)
    print(f"Heading target terkirim: {heading_target} derajat")

    print("\n=== TEST DEPTH TARGET ===")

    link.set_depth_target(depth_target)
    print(f"Depth target terkirim: {depth_target} meter")

    print("\n=== TEST SELESAI ===")

finally:
    if link:
        link.send_neutral()
        link.close()
