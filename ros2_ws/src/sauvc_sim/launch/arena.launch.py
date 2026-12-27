"""Launch one SAUVC arena, a simulated AUV, and the ROS transport bridge."""
from pathlib import Path
import tempfile
import yaml

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, OpaqueFunction, RegisterEventHandler, Shutdown
from launch.event_handlers import OnShutdown
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

from sauvc_sim.arena import build_world
from sauvc_sim.bridge_layout import bridge_groups, camera_qos, water_camera_bridges
from sauvc_sim.qualification import MAX_SPEED_SCALE
from sauvc_sim.conditions import load_conditions


def start(context):
    arena = LaunchConfiguration('arena').perform(context)
    edition=LaunchConfiguration('edition').perform(context)
    cameras = LaunchConfiguration('cameras').perform(context) == 'true'
    headless = LaunchConfiguration('headless').perform(context) == 'true'
    autonomous = LaunchConfiguration('autonomous').perform(context) == 'true'
    lane = int(LaunchConfiguration('lane').perform(context))
    mode = LaunchConfiguration('mode').perform(context)
    perception = LaunchConfiguration('perception').perform(context) == 'true'
    vehicle_model=LaunchConfiguration('vehicle_model').perform(context)
    physical=vehicle_model=='dynamic' or (vehicle_model=='auto' and autonomous and mode=='vision')
    surface_hold=LaunchConfiguration('surface_hold').perform(context)=='true'
    if surface_hold and not (physical and autonomous):raise ValueError('surface_hold requires dynamic autonomous mode')
    conditions=load_conditions(LaunchConfiguration('conditions_file').perform(context))
    if physical and mode!='vision':
        raise ValueError('dynamic vehicle requires vision mode')
    if autonomous and ((mode == 'vision' and not cameras) or
                       (arena == 'finals' and (not cameras or not perception or mode != 'vision'))):
        raise ValueError('visual autonomous requires cameras; finals also requires perception and vision mode')
    directory = tempfile.TemporaryDirectory(prefix='sauvc-')
    world = Path(directory.name) / f'{arena}.sdf'
    compact = LaunchConfiguration('compact').perform(context) == 'true'
    world.write_text(build_world(arena, cameras, lane,
                                float(LaunchConfiguration('lateral_offset').perform(context)),
                                float(LaunchConfiguration('yaw').perform(context)),
                                int(LaunchConfiguration('scene_variant').perform(context)),
                                int(LaunchConfiguration('blue_drum').perform(context)),physical,
                                LaunchConfiguration('fault').perform(context),
                                LaunchConfiguration('extended').perform(context)=='true',
                                int(LaunchConfiguration('pinger_drum').perform(context)),edition,conditions,
                                prefer_pinger=LaunchConfiguration('prefer_pinger').perform(context)=='true', compact=compact))
    actions = [
        RegisterEventHandler(OnShutdown(on_shutdown=[
            OpaqueFunction(function=lambda context: directory.cleanup()),
        ])),
        ExecuteProcess(cmd=['ign', 'gazebo', '-r', '-s', '--force-version', '6', str(world)], output='screen',
                       on_exit=Shutdown()),
    ]
    image_env={'FASTRTPS_DEFAULT_PROFILES_FILE':str(Path(get_package_share_directory('sauvc_sim'))/'config/fastdds-images.xml')}
    entries=yaml.safe_load((Path(get_package_share_directory('sauvc_sim'))/'config/bridge.yaml').read_text())
    if conditions['water_attenuation']:
        entries=water_camera_bridges(entries)
        actions.append(Node(package='sauvc_sim',executable='water_optics',
                            parameters=[{'attenuation':float(conditions['water_attenuation']),
                                         'color':[float(v) for v in conditions['water_color']],
                                         'ratio':[float(v) for v in conditions['water_ratio']]}],
                            additional_env=image_env,output='screen',on_exit=Shutdown()))
    for name,rows in bridge_groups(entries,LaunchConfiguration('bridge_layout').perform(context)).items():
        config_path=Path(directory.name)/(name+'.yaml')
        config_path.write_text(yaml.safe_dump(rows,sort_keys=False))
        qos=camera_qos(rows)
        actions.append(Node(package='sauvc_bridge',executable='parameter_bridge',name=name,
                            output='screen',parameters=[{'config_file':str(config_path),**qos}],
                            additional_env=image_env if qos else {}))
    if not headless:
        # Let launch own both processes instead of the Ruby GUI/server fork wrapper.
        actions.append(ExecuteProcess(cmd=['ign', 'gazebo', '-g', '--force-version', '6', str(world)],
                                      output='screen', on_exit=Shutdown()))
    if cameras and perception:
        actions.append(Node(package='sauvc_sim', executable='perception',
                            parameters=[{'arena': arena,'compact':compact}], additional_env=image_env, output='screen', on_exit=Shutdown()))
    video=LaunchConfiguration('video').perform(context)=='true'
    dvl=LaunchConfiguration('dvl').perform(context)=='true'
    if video and not (physical and arena=='qualification' and not autonomous):
        raise ValueError('video needs dynamic qualification arena, autonomous:=false')
    if physical:
        for executable in ('state_estimator','propulsion'):
            actions.append(Node(package='sauvc_sim',executable=executable,parameters=[dict(
                lane=lane,arena=arena,edition=edition,surface_hold=surface_hold,lateral_offset=float(LaunchConfiguration('lateral_offset').perform(context)),
                use_dvl=dvl and not video,prior_error_x=float(conditions['prior_error'][0]),prior_error_y=float(conditions['prior_error'][1]))],
                output='screen',on_exit=Shutdown()))
    if video:
        actions.append(Node(package='sauvc_sim',executable='video_mission',parameters=[LaunchConfiguration('video_params').perform(context) and yaml.safe_load(LaunchConfiguration('video_params').perform(context)) or {}],output='screen',on_exit=Shutdown()))
    if autonomous:
        params = {'lane': lane,'edition':edition, 'mode': mode,'dvl':dvl,
                  'physical':physical,
                  'speed_scale': float(LaunchConfiguration('speed_scale').perform(context)),
                  'output': LaunchConfiguration('output').perform(context),
                  'fault': LaunchConfiguration('fault').perform(context)}
        executables=('qualification_referee','command_guard','qualification')
        if arena == 'finals':
            params={'mission':'finals','physical':physical,'edition':edition,'output':LaunchConfiguration('output').perform(context),
                    'flare_order':LaunchConfiguration('flare_order').perform(context),
                    'prefer_pinger':LaunchConfiguration('prefer_pinger').perform(context)=='true',
                    'extended':LaunchConfiguration('extended').perform(context)=='true',
                    'fault':LaunchConfiguration('fault').perform(context)}
            executables=('arena_referee','command_guard','arena_mission')
        for executable in executables:
            node_params=dict(params)
            if executable=='arena_mission':
                node_params['compact'] = compact
            if executable=='arena_referee':
                node_params.update(surface_hold=surface_hold,scene_variant=int(LaunchConfiguration('scene_variant').perform(context)),
                                   blue_drum=int(LaunchConfiguration('blue_drum').perform(context)),
                                   pinger_drum=int(LaunchConfiguration('pinger_drum').perform(context)))
            actions.append(Node(package='sauvc_sim', executable=executable,
                                parameters=[node_params], output='screen', on_exit=Shutdown()))
    return actions


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('bridge_layout',default_value='isolated',choices=['single','isolated'],
                              description='Isolate camera traffic from sensors/control; single for A/B diagnosis'),
        DeclareLaunchArgument('edition',default_value='2027',choices=['2027','2026']),
        DeclareLaunchArgument('arena', default_value='qualification', choices=['qualification', 'finals']),
        DeclareLaunchArgument('headless', default_value='false', choices=['true', 'false']),
        DeclareLaunchArgument('cameras', default_value='true', choices=['true', 'false']),
        DeclareLaunchArgument('perception', default_value='true', choices=['true', 'false']),
        DeclareLaunchArgument('autonomous', default_value='false', choices=['true', 'false']),
        DeclareLaunchArgument('vehicle_model',default_value='auto',choices=['auto','ideal','dynamic']),
        DeclareLaunchArgument('lane', default_value='1', choices=['1', '2','3']),
        DeclareLaunchArgument('mode', default_value='vision', choices=['vision', 'odom']),
        DeclareLaunchArgument('speed_scale', default_value=str(MAX_SPEED_SCALE)),
        DeclareLaunchArgument('lateral_offset', default_value='0.0'),
        DeclareLaunchArgument('yaw', default_value='0.0'),
        DeclareLaunchArgument('output', default_value=''),
        DeclareLaunchArgument('video',default_value='false',choices=['true','false']),
        DeclareLaunchArgument('dvl',default_value='false',choices=['true','false'],description='Kapal asli tanpa DVL; true = misi lama berbasis posisi DVL'),
        DeclareLaunchArgument('video_params',default_value=''),
        DeclareLaunchArgument('surface_hold',default_value='false',choices=['true','false']),
        DeclareLaunchArgument('conditions_file',default_value=''),
        DeclareLaunchArgument('prefer_pinger',default_value='false',choices=['true','false']),
        DeclareLaunchArgument('compact',default_value='false',choices=['true','false']),
        DeclareLaunchArgument('extended',default_value='false',choices=['true','false']),
        DeclareLaunchArgument('pinger_drum',default_value='0',choices=['0','1','2','3','4']),
        DeclareLaunchArgument('flare_order', default_value='B-R-Y'),
        DeclareLaunchArgument('scene_variant', default_value='0',choices=['0','1','2']),
        DeclareLaunchArgument('blue_drum', default_value='1',choices=['1','2','3','4']),
        DeclareLaunchArgument('fault', default_value='none',
                             choices=['none', 'camera_loss', 'command_loss',
                                      'odom_loss', 'contact_loss', 'clock_loss','imu_loss',
                                      'pressure_loss','dvl_loss','actuator_loss']),
        OpaqueFunction(function=start),
    ])
