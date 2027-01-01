"""Kamera DWE -> YoloDetector (TensorRT + verifier tiang oranye) -> Tracker -> /auv/detections (JSON).

Jalan dengan python venv vision (launch: prefix). /auv/image/compressed 5 Hz untuk rqt/rviz/ros2 bag;
viewer browser lama tetap ada (view_port, 0 = mati). camera boleh file video (uji dari rekaman).
"""
import glob
import json
import threading
import time

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CompressedImage
from std_msgs.msg import Bool, String

import auv_real.logic  # noqa: F401  (sys.path ke auv_autonomy)
from auv_autonomy.control import Tracker, Params


class CameraNode(Node):
    def __init__(self):
        super().__init__('camera_node')
        dp = self.declare_parameter
        camera = dp('camera', '').value or (glob.glob('/dev/v4l/by-id/*exploreHD*index0') or [''])[0]
        engine = dp('engine', '').value or None
        from auv_autonomy.perception import YoloDetector
        self.det = YoloDetector(camera, verify=dp('verify', True).value, engine=engine, threshold=dp('threshold', .5).value)
        self.args = dp('max_jump', 150.).value, Params().max_age, dp('smooth', .4).value
        self.tracker = Tracker(*self.args)
        self.viewer = None
        port = dp('view_port', 8090).value
        if port:
            from auv_autonomy.viewer import Viewer
            self.viewer = Viewer(port)
        self.pub = self.create_publisher(String, '/auv/detections', qos_profile_sensor_data)
        self.pub_img = self.create_publisher(CompressedImage, '/auv/image/compressed', qos_profile_sensor_data)
        self.reset = False
        self.create_subscription(Bool, '/auv/run', self.on_run, 10)
        threading.Thread(target=self.loop, daemon=True).start()

    def on_run(self, m):
        if m.data:
            self.reset = True  # tiap run mulai bersih

    def loop(self):
        last_img, frames, t0 = 0., 0, time.monotonic()
        while rclpy.ok():
            raw, stamp = self.det.read()
            if not stamp:
                continue
            if self.reset:
                self.tracker, self.reset = Tracker(*self.args), False
            dets = self.tracker.update(raw, stamp, self.det.candidates)
            self.pub.publish(String(data=json.dumps(dict(
                stamp=stamp, raw=len(raw), rejected=sorted(set(getattr(self.det, 'rejected', []) or [])),
                dets=[dict(label=d.label, x=d.x, width=d.width, score=d.score, h=d.height) for d in dets]))))
            frames += 1
            if time.monotonic() - t0 >= 5:
                self.get_logger().info(f'{frames / (time.monotonic() - t0):.1f} fps, {len(raw)} det, ikut '
                                       + (' '.join(f'{d.label}@{d.x:+.0f}' for d in dets) or '-'))
                frames, t0 = 0, time.monotonic()
            if stamp - last_img >= .2:
                last_img = stamp
                jpg = self.det.jpeg(dets)
                msg = CompressedImage(format='jpeg', data=jpg)
                msg.header.stamp = self.get_clock().now().to_msg()
                self.pub_img.publish(msg)
                if self.viewer:
                    self.viewer.publish(jpg)


def main():
    rclpy.init()
    node = CameraNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.det.close()
        if node.viewer:
            node.viewer.close()
        node.destroy_node()
        rclpy.try_shutdown()
