"""Kualifikasi kapal asli: MAVROS + pixhawk_node + mission_node + camera_node.

ros2 launch auv_real qual.launch.py                       # kering: tidak pernah ARM (send:=false)
ros2 launch auv_real qual.launch.py send:=true depth:=0.35  # kolam: switch ON = ARM + misi, OFF = stop + DISARM
ros2 launch auv_real qual.launch.py task:=flare order:=yellow_flare,blue_flare,red_flare engine:=$HOME/AUV/vision-test/reports/jetson-export-arena-v3  # final: tabrak flare
ros2 launch auv_real qual.launch.py camera:=$HOME/AUV/logs/video/x.mkv   # vision dari rekaman
"""
import os

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration as C
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue

HOME = os.path.expanduser('~')
ARGS = dict(send='false', depth='0.5', dive_push='380.0', speed='0.15', pass_s='4.0', leg_s='90.0', turn_s='25.0', task='qual', order='red_flare,yellow_flare,blue_flare',
            threshold='0.5', view_port='8090', camera='',
            engine=f'{HOME}/AUV/vision-test/reports/jetson-export-gate-mix-320-fp16-v3',
            fcu_url='udp://127.0.0.1:14551@',  # output MAVProxy yang dulu dipakai run.py
            vision_python=f'{HOME}/AUV/vision-test/.venv-jetson/bin/python')


def v(name, kind=str):
    return ParameterValue(C(name), value_type=kind)


def generate_launch_description():
    camera = dict(engine=C('engine'), threshold=v('threshold', float), view_port=v('view_port', int))
    return LaunchDescription([DeclareLaunchArgument(k, default_value=d) for k, d in ARGS.items()] + [
        Node(package='mavros', executable='mavros_node', name='mavros', namespace='mavros', output='screen',
             parameters=[dict(fcu_url=C('fcu_url'), gcs_url='', tgt_system=1, tgt_component=1,
                              # ArduSub hanya menerima MANUAL_CONTROL dari SYSID_MYGCS (255); 191 = onboard computer
                              system_id=255, component_id=191,
                              plugin_allowlist=['sys_status', 'sys_time', 'command', 'global_position', 'imu',
                                                'manual_control'])]),
        Node(package='auv_real', executable='pixhawk_node', output='screen', parameters=[dict(send=v('send', bool))]),
        Node(package='auv_real', executable='mission_node', output='screen',
             parameters=[dict(depth=v('depth', float), dive_push=v('dive_push', float), speed=v('speed', float),
                              pass_s=v('pass_s', float), leg_s=v('leg_s', float), turn_s=v('turn_s', float),
                              task=C('task'), order=C('order'))]),
        # TensorRT/ultralytics ada di venv vision, bukan python sistem
        Node(package='auv_real', executable='camera_node', output='screen', prefix=[C('vision_python'), ' '],
             parameters=[camera | dict(camera=C('camera'))]),
    ])
