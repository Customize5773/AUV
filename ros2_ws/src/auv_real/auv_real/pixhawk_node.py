"""Satu-satunya pengirim ke Pixhawk, lewat MAVROS: MANUAL_CONTROL 20 Hz + switch pin 31 (ARM/DISARM).

Masuk : /auv/cmd_vel (Twist: linear.x maju, linear.y geser, angular.z yaw; fraksi -1..1),
        /auv/depth_target, /auv/dive_push, /auv/heading_target (Float32, NaN = tidak ada), /auv/finished (Bool)
Keluar: /mavros/manual_control/send, /auv/depth (m dari permukaan saat ARM), /auv/run (Bool)
Mode Pixhawk tidak diubah: ARM hanya bila sudah ALT_HOLD. send:=false -> tidak pernah ARM (uji kering).
"""
import threading
import time

import rclpy
from rclpy.executors import ExternalShutdownException
from geometry_msgs.msg import Twist
from mavros_msgs.msg import ManualControl, State
from mavros_msgs.srv import CommandBool
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from std_msgs.msg import Bool, Float32, Float64

from auv_real.logic import NEUTRAL, StickMixer, nan_none


class PixhawkNode(Node):
    def __init__(self):
        super().__init__('pixhawk_node')
        self.send = self.declare_parameter('send', False).value
        self.state = State()
        self.cmd = self.cmd_time = None
        self.depth_target = self.heading_target = None
        self.push = 0.
        self.raw_depth, self.zero, self.zero_pending = None, 0., False
        self.depth = None; self.depth_time = 0.
        self.yaw = None; self.yaw_time = 0.
        self.switch, self.on_count = 0, 0
        self.running, self.need_off, self.last_arm_call = False, False, 0.
        self.mixer = StickMixer()

        self.pub_mc = self.create_publisher(ManualControl, '/mavros/manual_control/send', 10)
        self.pub_depth = self.create_publisher(Float32, '/auv/depth', 10)
        self.pub_run = self.create_publisher(Bool, '/auv/run', 10)
        self.arming = self.create_client(CommandBool, '/mavros/cmd/arming')
        self.create_subscription(State, '/mavros/state', lambda m: setattr(self, 'state', m), 10)
        self.create_subscription(Float64, '/mavros/global_position/rel_alt', self.on_alt, qos_profile_sensor_data)
        self.create_subscription(Float64, '/mavros/global_position/compass_hdg', self.on_hdg, qos_profile_sensor_data)
        self.create_subscription(Twist, '/auv/cmd_vel', self.on_cmd, 10)
        self.create_subscription(Float32, '/auv/depth_target', lambda m: setattr(self, 'depth_target', nan_none(m.data)), 10)
        self.create_subscription(Float32, '/auv/dive_push', lambda m: setattr(self, 'push', float(m.data)), 10)
        self.create_subscription(Float32, '/auv/heading_target', lambda m: setattr(self, 'heading_target', nan_none(m.data)), 10)
        self.create_subscription(Bool, '/auv/finished', lambda m: m.data and self.running and self.stop('misi selesai'), 10)
        self.create_timer(1 / 20, self.tick)
        self.create_timer(.2, self.supervise)
        if self.send:
            from auv_autonomy.arm_switch import read_switch
            self.read_switch = read_switch
            threading.Thread(target=self.poll_switch, daemon=True).start()
        self.get_logger().info(f'send={self.send} (false = tidak pernah ARM)')

    def poll_switch(self):  # gpioget bisa blok sampai 1 s: jangan di executor
        while rclpy.ok():
            self.switch = self.read_switch()
            time.sleep(.2)

    def on_alt(self, m):
        self.raw_depth = -m.data
        if self.zero_pending:  # pesan pertama setelah ARM = permukaan (baro Pixhawk geser ~0,6 m, 29 Des)
            self.zero, self.zero_pending = self.raw_depth, False
            self.get_logger().info(f'permukaan: depth Pixhawk {self.raw_depth:.3f} m -> dinolkan')
            return
        if self.running:
            self.depth, self.depth_time = self.raw_depth - self.zero, time.monotonic()
            self.pub_depth.publish(Float32(data=self.depth))

    def on_hdg(self, m):
        self.yaw, self.yaw_time = float(m.data), time.monotonic()

    def on_cmd(self, m):
        self.cmd, self.cmd_time = (m.linear.x, m.linear.y, m.angular.z), time.monotonic()

    def call_arm(self, value):
        now = time.monotonic()
        if now - self.last_arm_call < 1. or not self.arming.service_is_ready():
            return
        self.last_arm_call = now
        self.arming.call_async(CommandBool.Request(value=value))
        self.get_logger().info('ARM' if value else 'DISARM')

    def stop(self, why):
        self.get_logger().info(f'berhenti: {why}')
        self.running, self.cmd, self.depth_target, self.heading_target, self.push = False, None, None, None, 0.
        self.pub_run.publish(Bool(data=False))
        self.call_arm(False)

    def supervise(self):
        if not self.send:
            return
        self.on_count = self.on_count + 1 if self.switch else 0
        if not self.switch:
            if self.running:
                self.stop('switch OFF')
            self.need_off = False
            if self.state.armed:  # OFF tapi Pixhawk masih ARM: disarm lagi
                self.call_arm(False)
            return
        if self.running:
            if not self.state.armed and self.depth is not None:
                self.stop('Pixhawk DISARM sendiri')
            return
        if self.need_off or self.on_count < 2:  # ON dua kali berturut; setelah selesai wajib OFF dulu
            return
        if self.state.mode != 'ALT_HOLD':
            self.get_logger().warn(f'mode {self.state.mode!r}, bukan ALT_HOLD: tidak ARM', throttle_duration_sec=5)
            return
        if not self.state.armed:
            self.call_arm(True)
            return
        self.zero_pending, self.depth, self.running, self.need_off = True, None, True, True
        self.pub_run.publish(Bool(data=True))

    def tick(self):
        now = time.monotonic()
        x, y, z, r = NEUTRAL
        if self.running and self.state.armed:
            x, y, z, r = self.mixer.compute(now, self.cmd, self.cmd_time or 0., self.depth_target, self.depth,
                                            self.depth_time, self.push, self.heading_target, self.yaw, self.yaw_time)
        if not self.send:
            return
        self.pub_mc.publish(ManualControl(x=float(x), y=float(y), z=float(z), r=float(r)))


def main():
    from rclpy.signals import SignalHandlerOptions
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)  # Ctrl-C: konteks tetap hidup untuk netral + DISARM
    node = PixhawkNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node.send:
            node.pub_mc.publish(ManualControl(x=0., y=0., z=500., r=0.))
            if node.arming.wait_for_service(timeout_sec=1.):
                future = node.arming.call_async(CommandBool.Request(value=False))
                rclpy.spin_until_future_complete(node, future, timeout_sec=2.)
                node.get_logger().info(f'Ctrl-C: DISARM {future.result()}')
        node.destroy_node()
        rclpy.try_shutdown()
