from glob import glob
from setuptools import setup

setup(
    name='auv_real',
    version='0.1.0',
    packages=['auv_real'],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/auv_real']),
        ('share/auv_real', ['package.xml']),
        ('share/auv_real/launch', glob('launch/*.launch.py')),
    ],
    install_requires=['setuptools'],
    entry_points={'console_scripts': [
        'pixhawk_node = auv_real.pixhawk_node:main',
        'mission_node = auv_real.mission_node:main',
        'camera_node = auv_real.camera_node:main',
    ]},
    maintainer='HydroShips team',
    maintainer_email='hydroships@example.invalid',
    description='Autonomy kapal asli lewat ROS 2 + MAVROS',
    license='Proprietary',
)
