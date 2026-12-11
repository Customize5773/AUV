"""Jalankan langkah video_run.py di Gazebo (kirim /sauvc/cmd_vel). Pakai: bash tools/ros.sh python tools/video_run_sim.py [--steps ...]
Simulator = kecepatan (closed-loop, kedalaman ditahan), kapal asli = stick open-loop: ini untuk melihat urutan, bukan kalibrasi.
"""
import argparse, math, sys, time
from pathlib import Path
import rclpy
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from rclpy.qos import qos_profile_sensor_data

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'autonomy'))
from video_run import DEFAULT, parse  # noqa: E402

# ponytail: skala kasar. Putar dikalibrasi dari uji kolam 11 Des: level 300 x 6 s = ~90 derajat.
YAW_RAD_S_PER_LEVEL = math.radians(90) / 6 / 300
SPEED_M_S_PER_LEVEL, VERT_M_S_PER_LEVEL = .9 / 500, .3 / 500


def twist(name, level, down):
    t = Twist(); t.linear.z = down * VERT_M_S_PER_LEVEL
    if name == 'maju': t.linear.x = level * SPEED_M_S_PER_LEVEL
    if name == 'samping': t.linear.y = -level * SPEED_M_S_PER_LEVEL   # ROS y+ = kiri
    if name == 'putar': t.angular.z = -level * YAW_RAD_S_PER_LEVEL    # ROS z+ = CCW; putar+ = CW
    if name == 'naik': t.linear.z = level * VERT_M_S_PER_LEVEL
    return t


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--steps', default=DEFAULT); ap.add_argument('--down', type=int, default=0)
    a = ap.parse_args(); steps = parse(a.steps)
    rclpy.init(); node = rclpy.create_node('video_run_sim'); pub = node.create_publisher(Twist, '/sauvc/cmd_vel', 10)
    pose = {}
    def odom(m):
        q = m.pose.pose.orientation
        pose.update(z=m.pose.pose.position.z, yaw=math.degrees(math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y ** 2 + q.z ** 2))))
    node.create_subscription(Odometry, '/sauvc/state/odom', odom, qos_profile_sensor_data)
    print('menunggu estimasi simulator...', flush=True)
    while 'z' not in pose: rclpy.spin_once(node, timeout_sec=.1)
    time.sleep(2)
    try:
        for name, level, seconds in steps:
            cmd, end = twist(name, level, a.down), time.monotonic() + seconds
            print(f'mulai {name} {level:+d} {seconds} s  | z={pose["z"]:.2f} m yaw={pose["yaw"]:.0f}', flush=True)
            while time.monotonic() < end:
                pub.publish(cmd); rclpy.spin_once(node, timeout_sec=.05)
        print(f'selesai | z={pose["z"]:.2f} m yaw={pose["yaw"]:.0f}', flush=True)
    finally:
        for _ in range(10): pub.publish(Twist()); time.sleep(.05)
        rclpy.shutdown()


if __name__ == '__main__': main()
