from glob import glob
from setuptools import setup

setup(
    name='sauvc_sim',
    version='0.1.0',
    packages=['sauvc_sim'],
    package_data={'sauvc_sim': ['*.so', 'fortress_sensors/LICENSE', 'meshes/*.obj', 'meshes/*.mtl', 'meshes/*.json', 'pool_assets/*.obj', 'pool_assets/*.png']},
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/sauvc_sim']),
        ('share/sauvc_sim', ['package.xml']),
        ('share/sauvc_sim/launch', glob('launch/*.launch.py')),
        ('share/sauvc_sim/config', glob('config/*.yaml')+glob('config/*.json')+glob('config/*.xml')),
    ],
    install_requires=['setuptools'],
    entry_points={'console_scripts': [
        'water_optics = sauvc_sim.water_optics:main',
        'qualification = sauvc_sim.runtime:mission_main',
        'qualification_referee = sauvc_sim.runtime:referee_main',
        'command_guard = sauvc_sim.runtime:guard_main',
        'perception = sauvc_sim.perception:main',
        'arena_mission = sauvc_sim.arena_runtime:mission_main',
        'arena_referee = sauvc_sim.arena_runtime:referee_main',
        'video_mission = sauvc_sim.video_runtime:main',
        'state_estimator = sauvc_sim.physical_runtime:estimator_main',
        'propulsion = sauvc_sim.physical_runtime:propulsion_main',
    ]},
    maintainer='HydroShips team',
    maintainer_email='hydroships@example.invalid',
    description='SAUVC reference arenas for Gazebo Fortress',
    license='Proprietary',
)
