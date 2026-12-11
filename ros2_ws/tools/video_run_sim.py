"""Jalankan langkah video_run.py di Gazebo (kirim /sauvc/cmd_vel). Pakai: bash tools/ros.sh python tools/video_run_sim.py [--steps ...]
Simulator = kecepatan (closed-loop, kedalaman ditahan), kapal asli = stick open-loop: ini untuk melihat urutan, bukan kalibrasi.
"""
import argparse, math, os, re, select, sys, time
from pathlib import Path
import rclpy
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from rclpy.qos import qos_profile_sensor_data

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'autonomy'))
from video_run import DEFAULT, parse, wait_switch  # noqa: E402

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
    ap.add_argument('--follow', action='store_true', help='ikuti output video_run.py kapal asli dari stdin (ssh ... | video_run_sim.py --follow)')
    ap.add_argument('--switch-after', type=float, help='simulasi switch pin 31 ditekan setelah N detik')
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
    if a.follow:
        return follow(node, pub, pose, a.down)
    if a.switch_after is not None:
        t0 = time.monotonic(); print(f'menunggu switch pin 31 (simulasi ditekan pada {a.switch_after} s), kapal diam...', flush=True)
        wait_switch(lambda: time.monotonic() - t0 < a.switch_after, idle=lambda: (pub.publish(Twist()), rclpy.spin_once(node, timeout_sec=.05)))
        print(f'SWITCH DITEKAN ({time.monotonic() - t0:.1f} s) -> arm, misi mulai', flush=True)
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


STEP = re.compile(r'mulai (\w+) ([+-]\d+) selama')


def follow(node, pub, pose, down):
    """Baca output kapal asli; tiap 'mulai gerak level' -> gerak sama di Gazebo; selesai/Ctrl-C/putus -> diam."""
    print('Gazebo siap, mengikuti kapal asli.', flush=True)
    cmd, buf, fd = Twist(), b'', sys.stdin.fileno()
    try:
        while True:
            if select.select([fd], [], [], .05)[0]:
                chunk = os.read(fd, 1024)
                if not chunk: break                      # ssh putus / program kapal selesai
                sys.stdout.write(chunk.decode(errors='replace')); sys.stdout.flush()
                buf += chunk
                *lines, buf = buf.split(b'\n')
                for line in lines:
                    line = line.decode(errors='replace')
                    m = STEP.search(line)
                    if m: cmd = twist(m[1], int(m[2]), down)
                    elif 'selesai' in line or 'Ctrl-C' in line: cmd = Twist()
                    if m or 'selesai' in line:
                        print(f'  [gazebo] z={pose["z"]:.2f} m yaw={pose["yaw"]:.0f}', flush=True)
            pub.publish(cmd); rclpy.spin_once(node, timeout_sec=0)
    finally:
        for _ in range(10): pub.publish(Twist()); time.sleep(.05)
        rclpy.shutdown()


if __name__ == '__main__': main()
