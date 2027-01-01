"""Misi kualifikasi: /auv/run naik -> menyelam -> Qualifier -> /auv/finished. Tidak menyentuh Pixhawk langsung."""
import json
import time

import rclpy
from rclpy.executors import ExternalShutdownException
from geometry_msgs.msg import Twist
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from std_msgs.msg import Bool, Float32, Float64, String

from auv_real.logic import Mission, Params, detections_from


class MissionNode(Node):
    def __init__(self):
        super().__init__('mission_node')
        p = {k: self.declare_parameter(k, v).value for k, v in vars(Params()).items()}
        depth = self.declare_parameter('depth', .5).value
        if not .1 <= depth <= 2.:  # kolam 1,28-2 m; cegah salah ketik (29 Des: --depth 8.0)
            raise SystemExit('depth harus 0,1..2,0 m')
        self.mission = Mission(depth, self.declare_parameter('dive_push', 380.).value,
                               pass_s=self.declare_parameter('pass_s', 4.).value, params=Params(**p),
                               leg_s=self.declare_parameter('leg_s', 90.).value,
                               turn_s=self.declare_parameter('turn_s', 25.).value,
                               task=self.declare_parameter('task', 'qual').value,
                               order=self.declare_parameter('order', 'red_flare,yellow_flare,blue_flare').value.split(','))
        self.running, self.depth, self.heading, self.dets, self.det_stamp, self.last_state = False, None, None, [], 0., ''
        self.pub_cmd = self.create_publisher(Twist, '/auv/cmd_vel', 10)
        self.pub_dt = self.create_publisher(Float32, '/auv/depth_target', 10)
        self.pub_push = self.create_publisher(Float32, '/auv/dive_push', 10)
        self.pub_ht = self.create_publisher(Float32, '/auv/heading_target', 10)
        self.pub_fin = self.create_publisher(Bool, '/auv/finished', 10)
        self.pub_state = self.create_publisher(String, '/auv/state', 10)
        self.create_subscription(Bool, '/auv/run', lambda m: setattr(self, 'running', m.data), 10)
        self.create_subscription(Float32, '/auv/depth', lambda m: setattr(self, 'depth', m.data), 10)
        self.create_subscription(Float64, '/mavros/global_position/compass_hdg',
                                 lambda m: setattr(self, 'heading', float(m.data)), qos_profile_sensor_data)
        self.create_subscription(String, '/auv/detections', self.on_dets, qos_profile_sensor_data)
        self.create_timer(1 / 20, self.tick)

    def on_dets(self, m):
        d = json.loads(m.data)
        self.dets, self.det_stamp = detections_from(d['dets']), d['stamp']  # stamp = time.monotonic kamera

    def tick(self):
        now = time.monotonic()
        if not self.running:
            self.depth = None  # depth baru datang setelah ARM + nol permukaan
        out = self.mission.step(now, self.running, self.depth, self.heading, self.dets, now - self.det_stamp)
        f, l, y = out['cmd']
        t = Twist(); t.linear.x, t.linear.y, t.angular.z = float(f), float(l), float(y)
        self.pub_cmd.publish(t)
        nan = float('nan')
        self.pub_dt.publish(Float32(data=nan if out['depth_target'] is None else float(out['depth_target'])))
        self.pub_push.publish(Float32(data=float(out['push'])))
        self.pub_ht.publish(Float32(data=nan if out['heading_target'] is None else float(out['heading_target'])))
        if out['finished']:
            self.pub_fin.publish(Bool(data=True))
        if out['state'] != self.last_state:
            self.last_state = out['state']
            self.get_logger().info(f"{out['state']} depth={self.depth if self.depth is None else round(self.depth, 2)}")
        self.pub_state.publish(String(data=out['state']))


def main():
    rclpy.init()
    node = MissionNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
