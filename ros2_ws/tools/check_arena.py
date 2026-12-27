"""Run a complete visual ARENA mission, recording independent physical task proof."""
import argparse
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import time

import rclpy
from rclpy.qos import qos_profile_sensor_data
from ros_gz_interfaces.msg import Contacts
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from std_msgs.msg import String
from sauvc_sim.runtime import STATUS_QOS
from sauvc_sim.conditions import load_conditions


def stop_viewers(viewers):
    """Stop our viewer groups, including Qt children left after ros2 run exits."""
    forced=[]
    for viewer in viewers:
        try:os.killpg(viewer.pid,signal.SIGTERM)
        except ProcessLookupError:pass
    for viewer in viewers:
        try:viewer.wait(timeout=3)
        except subprocess.TimeoutExpired:pass
        try:
            os.killpg(viewer.pid,0)
            os.killpg(viewer.pid,signal.SIGKILL)
            forced.append(viewer.pid)
        except ProcessLookupError:pass
        viewer.wait()
    return forced


def payload_retained(physics, judgement):
    """Check the final released payload against the referee and native jaw evidence."""
    if not physics or judgement.get('payload_retrieved') is not True:
        return False
    sample = physics[-1]
    ball = sample.get('balls', {}).get('payload', {})
    if ball.get('released') is not True:
        return False
    if sample.get('magnet_attached') is True:  # magnet berkabel: bukti = ujung kabel
        point, tip = ball.get('position', ()), sample.get('magnet_position', ())
        return len(point) == len(tip) == 3 and math.dist(point, tip) < .075
    if not (sample.get('payload_attached') is True or
            sample.get('unlatched_bilateral_grip') is True):
        return False
    point, grip = ball.get('position', ()), sample.get('pickup_position', ())
    return len(point) == len(grip) == 3 and math.dist(point, grip) < .075


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bridge-layout',choices=['single','isolated'],default=None,help='Override bridge process isolation; omit to use launch default')
    parser.add_argument('--vehicle-model',choices=['auto','ideal','dynamic'],default='auto')
    parser.add_argument('--gui',action='store_true')
    parser.add_argument('--dvl',action='store_true',help='misi lama berbasis DVL (kapal asli tanpa DVL)')
    parser.add_argument('--pov',action='store_true',help='Open and verify both annotated camera viewers (requires --gui)')
    parser.add_argument('--edition',choices=['2026','2027'],default='2027')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--surface-hold',action='store_true')
    parser.add_argument('--hold-duration',type=float,default=30.,help='Hold measurement window in simulation seconds (at least 30)')
    parser.add_argument('--conditions',type=Path,help='JSON: sensor seed, world current, initial XY prior error, light scale, water attenuation (1/m)')
    parser.add_argument('--prefer-pinger',action='store_true')
    parser.add_argument('--compact',action='store_true')
    parser.add_argument('--extended',action='store_true')
    parser.add_argument('--pinger-drum',type=int,choices=[0,1,2,3,4],default=0)
    parser.add_argument('--order',default='B-R-Y')
    parser.add_argument('--scene-variant',type=int,choices=[0,1,2],default=0)
    parser.add_argument('--blue-drum',type=int,choices=[1,2,3,4],default=1)
    parser.add_argument('--fault',default='none',choices=['none','camera_loss','command_loss','odom_loss','contact_loss','clock_loss','imu_loss','pressure_loss','dvl_loss','actuator_loss'])
    args=parser.parse_args();args.output.parent.mkdir(parents=True,exist_ok=True)
    if args.surface_hold and (args.vehicle_model=='ideal' or args.fault not in ('','none')):parser.error('surface hold test requires dynamic vehicle and no early fault')
    if not math.isfinite(args.hold_duration) or args.hold_duration<30:parser.error('--hold-duration must be finite and at least 30')
    if not args.surface_hold and args.hold_duration!=30:parser.error('--hold-duration requires --surface-hold')
    test_conditions=load_conditions(args.conditions)
    if args.pov and not args.gui:parser.error('--pov requires --gui')
    rclpy.init();node=rclpy.create_node('arena_check')
    observed={'state':'','result':{},'trajectory':[],'physics':[],'commands':[],'estimates':[],'sensors':[],'dynamics':[],'health':[],'hold_status':[]}
    tracks={}
    acoustic={'samples':0,'contract_valid':True}
    def ping(m):
        p=json.loads(m.data);acoustic['samples']+=1
        acoustic['contract_valid'] &= set(p)=={'time','frequency_hz','tdoa_s'} and len(p['tdoa_s'])==4
    node.create_subscription(String,'/sauvc/acoustics',ping,10)
    def result(m): observed['result']=json.loads(m.data)
    def state(m): observed['state']=m.data
    def physics(m): observed['physics'].append(json.loads(m.data))
    def odom(m):
        p,q=m.pose.pose.position,m.pose.pose.orientation
        observed['trajectory'].append([m.header.stamp.sec+m.header.stamp.nanosec*1e-9,p.x,p.y,p.z,math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z))])
    def command(m): observed['commands'].append([time.monotonic(),m.linear.x,m.linear.y,m.linear.z,m.angular.z])
    def perception(m):
        packet=json.loads(m.data)
        for obj in packet.get('detections',[]):
            if not obj.get('confirmed'): continue
            row=tracks.setdefault(obj['label'],dict(confirmed_frames=0,max_hits=0,ids=[]))
            row['confirmed_frames']+=1
            row['max_hits']=max(row['max_hits'],obj['track_hits'])
            if obj['track_id'] not in row['ids']: row['ids'].append(obj['track_id'])
    if args.compact:
        observed['pickup_contacts']={}
        def pickup_contact(msg):
            if observed['state'] not in ('ALIGN_PICKUP','DESCEND_PICKUP','LIFT_PICKUP'):return
            stamp=msg.header.stamp.sec+msg.header.stamp.nanosec*1e-9
            for contact in msg.contacts:
                pair=' | '.join(sorted((contact.collision1.name,contact.collision2.name)))
                row=observed['pickup_contacts'].setdefault(pair,{'first':stamp,'last':stamp,'samples':0})
                row['last']=stamp
                row['samples']+=1
        node.create_subscription(Contacts,'/sauvc/contacts',pickup_contact,qos_profile_sensor_data)
    node.create_subscription(String,'/sauvc/arena/result',result,STATUS_QOS)
    node.create_subscription(String,'/sauvc/arena/state',state,STATUS_QOS)
    node.create_subscription(String,'/sauvc/arena/physics',physics,10)
    node.create_subscription(Odometry,'/sauvc/odom',odom,qos_profile_sensor_data)
    node.create_subscription(Twist,'/sauvc/cmd_vel',command,10)
    for camera in ('front','bottom'):
        node.create_subscription(String,'/sauvc/perception/'+camera,perception,10)
    def estimate(m):
        p,q=m.pose.pose.position,m.pose.pose.orientation
        observed['estimates'].append([m.header.stamp.sec+m.header.stamp.nanosec*1e-9,p.x,p.y,p.z,math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z))])
    node.create_subscription(Odometry,'/sauvc/state/odom',estimate,qos_profile_sensor_data)
    node.create_subscription(String,'/sauvc/state/health',lambda m:observed['health'].append(json.loads(m.data)),10)
    node.create_subscription(String,'/sauvc/sensors',lambda m:observed['sensors'].append(json.loads(m.data)),10)
    node.create_subscription(String,'/sauvc/dynamics/telemetry',lambda m:observed['dynamics'].append(json.loads(m.data)),10)
    node.create_subscription(String,'/sauvc/surface_hold/status',lambda m:observed['hold_status'].append(json.loads(m.data)),10)
    report={'compact':args.compact,'bridge_layout':args.bridge_layout,'vehicle_model':args.vehicle_model,'passed':False,'edition':args.edition,'order':args.order,'fault':args.fault,
            'scene_variant':args.scene_variant,'blue_drum':args.blue_drum,
            'prefer_pinger':args.prefer_pinger,'extended':args.extended,'pinger_drum':args.pinger_drum,'conditions':test_conditions,'surface_hold':args.surface_hold}
    viewers=[];viewer_logs=[];pov_windows=[]
    with args.output.with_suffix('.log').open('w') as log:
        process=subprocess.Popen(['bash','tools/ros.sh','launch','sauvc_sim','arena.launch.py',
            'arena:=finals',f'compact:={str(args.compact).lower()}',f'vehicle_model:={args.vehicle_model}',f'dvl:={str(args.dvl).lower()}',f'edition:={args.edition}','autonomous:=true',f'headless:={str(not args.gui).lower()}',f'flare_order:={args.order}',
            f'scene_variant:={args.scene_variant}',f'blue_drum:={args.blue_drum}',
            f'prefer_pinger:={str(args.prefer_pinger).lower()}', f'extended:={str(args.extended).lower()}',f'pinger_drum:={args.pinger_drum}',
            f'surface_hold:={str(args.surface_hold).lower()}',
            *([f'conditions_file:={args.conditions.resolve()}'] if args.conditions else []),
            *([f'bridge_layout:={args.bridge_layout}'] if args.bridge_layout else []),
            f'fault:={args.fault}',f'output:={args.output.with_suffix("")}'],
            stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        try:
            if args.pov:
                from pov_windows import viewer_command
                for camera in ('front','bottom'):
                    viewer_log=args.output.with_name(args.output.stem+'-pov-'+camera+'.log').open('w')
                    viewer_logs.append(viewer_log)
                    viewers.append(subprocess.Popen(viewer_command(camera),stdout=viewer_log,
                        stderr=subprocess.STDOUT,start_new_session=True))
            deadline=time.monotonic()+1000+(3*args.hold_duration if args.surface_hold else 0)
            terminal_since=None
            terminal_sim=None
            last_state=None
            while time.monotonic()<deadline:
                if any(v.poll() is not None for v in viewers):raise RuntimeError(f'POV viewer exited during mission: exit_codes={[v.poll() for v in viewers]}')
                rclpy.spin_once(node,timeout_sec=.1)
                if process.poll() is not None: raise RuntimeError('launch exited before completion')
                if args.pov and not pov_windows and observed['state'] not in ('','WAIT','WAIT_READY'):
                    from pov_windows import arrange
                    pov_windows=arrange(viewers)
                if last_state!=observed['state']:
                    last_state=observed['state']
                    print(last_state,observed['trajectory'][-1] if observed['trajectory'] else '',flush=True)
                terminal=last_state in ('DONE','ABORT') or observed['result'].get('phase')=='FAILED'
                if terminal and terminal_since is None: terminal_since=time.monotonic()
                if terminal_since is not None and time.monotonic()-terminal_since>2:
                    if args.surface_hold and observed['state']=='DONE':
                        if not observed['trajectory']:continue
                        if terminal_sim is None:terminal_sim=observed['trajectory'][-1][0]
                        if observed['trajectory'][-1][0]-terminal_sim<args.hold_duration+5:continue
                    stable=len(observed['trajectory'])>20 and math.dist(observed['trajectory'][-1][1:4],observed['trajectory'][-20][1:4])<.01
                    # Tunggu vonis referee (STOPPED butuh diam 1 s sim) agar tidak membaca hasil sebelum dinilai.
                    verdict=observed['result'].get('passed') or observed['result'].get('phase')=='FAILED'
                    if (args.vehicle_model=='ideal' or stable) and verdict or time.monotonic()-terminal_since>40:break
            else: raise TimeoutError('ARENA mission/hold exceeded wall-time deadline')
            recent=observed['commands'][-10:]
            zero=len(recent)==10 and all(all(abs(v)<1e-6 for v in row[1:]) for row in recent)
            stationary=len(observed['trajectory'])>20 and math.dist(observed['trajectory'][-1][1:4],observed['trajectory'][-20][1:4])<.01
            success=last_state=='DONE' and observed['result'].get('passed',False)
            fault_verified=False
            if args.fault!='none':
                controller=Path(str(args.output.with_suffix(''))+'-controller.json')
                info=json.loads(controller.read_text()) if controller.exists() else {}
                key={'camera_loss':'front','contact_loss':'contacts','imu_loss':'gyro','pressure_loss':'pressure_pa'}.get(args.fault,args.fault.removesuffix('_loss'))
                fault_verified=('stale_'+key in (info.get('reason','')+' '+observed['result'].get('reason',''))
                                and bool(observed['trajectory']) and observed['trajectory'][-1][0]>=8)
                from check_qualification import NATIVE_FAULTS,native_fault_evidence,runtime_fault_evidence
                if args.fault in NATIVE_FAULTS:
                    report['fault_injection']=native_fault_evidence(observed,args.fault)
                    fault_verified=fault_verified and report['fault_injection']['passed']
                elif args.vehicle_model!='ideal':
                    report['fault_injection']=runtime_fault_evidence(args.output.with_suffix('.log').read_text(),args.fault,observed['dynamics'],12)
                    fault_verified=fault_verified and report['fault_injection']['passed']
            if args.vehicle_model!='ideal':
                from check_qualification import estimation_errors,calibration_evidence
                truth=[s.node_name for s in node.get_subscriptions_info_by_topic('/sauvc/odom')]
                report['truth_subscribers']=truth
                consumers={s.node_name for s in node.get_subscriptions_info_by_topic('/sauvc/arena/result')}
                report['referee_pose_isolated']=not bool({'sauvc_arena','sauvc_propulsion','sauvc_state_estimator','sauvc_command_guard'}&consumers)
                report['sensor_only_control']=not bool({'sauvc_arena','sauvc_propulsion','sauvc_state_estimator','sauvc_command_guard'}&set(truth))
                report['sensor_contract_valid']=bool(observed['sensors']) and all(set(p)<={'time','deployment_held','actuator_timeout','gyro','accel','mag','dvl','pressure_pa'} for p in observed['sensors'])
                report['estimation_error']=estimation_errors(observed['trajectory'],observed['estimates'],xy=args.dvl)
                report['estimation_error']['qualification_reference_passed']=report['estimation_error'].pop('passed')
                report['estimation_error']['reference_limits']={'max_xy_m':.2,'max_depth_m':.03,'max_yaw_rad':.03}
                report['estimated_state_available']=report['estimation_error']['samples']>50
                health=observed['health'][-1] if observed['health'] else {}
                report['dvl_calibration']={k:health.get(k) for k in ('dvl_bias_xy_mps','dvl_bias_samples','dvl_calibrating')}
                report['calibration_verification']=calibration_evidence(observed)
                report['dvl_calibration_valid']=report['calibration_verification']['passed']
                report['seven_thrusters']=bool(observed['dynamics']) and all(len(p['force_n'])==7 for p in observed['dynamics'])
                report['thrusters_zero']=bool(observed['dynamics']) and all(abs(f)<.05 for f in observed['dynamics'][-1]['force_n'])
            report.update(zero_command=zero,stationary=stationary,fault_verified=fault_verified,
                passed=zero and stationary and (success if args.fault=='none' else fault_verified and not success))
            if args.pov:
                report['pov_subscribers']={c:[s.node_name for s in node.get_subscriptions_info_by_topic(
                    f'/sauvc/perception/{c}/image_annotated') if s.node_name=='sauvc_pov_'+c]
                    for c in ('front','bottom')}
                report['pov_windows']=pov_windows
                report['pov_verified']=len(pov_windows)==2 and all(report['pov_subscribers'].values()) and all(v.poll() is None for v in viewers)
                report['passed']=report['passed'] and report['pov_verified']
            if args.surface_hold and success:
                from surface_hold_check import verify_hold
                report['hold_verification']=verify_hold(node,observed,args.hold_duration)
                report['passed']=report['passed'] and report['hold_verification']['passed']
            report['bridge_publishers']={topic:[p.node_name for p in node.get_publishers_info_by_topic(topic)]
                                         for topic in ('/clock','/sauvc/sensors','/sauvc/camera_front/image_raw')}
            report['bridge_qos']={topic:[dict(node=p.node_name,reliability=p.qos_profile.reliability.name,depth=p.qos_profile.depth) for p in node.get_publishers_info_by_topic(topic)] for topic in report['bridge_publishers']}
            report['bridge_publishers_unique']=all(len(v)==1 for v in report['bridge_publishers'].values())
            report['passed']=report['passed'] and report['bridge_publishers_unique']
        except Exception as exc:
            report['passed']=False
            report['error']=str(exc)
        finally:
            # Keep sensors publishing while the GUI handles its close request.
            if not args.gui and process.poll() is None:
                try:
                    pause=subprocess.run(['ign','service','-s','/world/sauvc_finals/control',
                        '--reqtype','ignition.msgs.WorldControl','--reptype','ignition.msgs.Boolean',
                        '--timeout','3000','--req','pause: true'],capture_output=True,text=True,timeout=5)
                    report['paused_before_shutdown']='data: true' in pause.stdout
                    drain=time.monotonic()+.15
                    while time.monotonic()<drain:rclpy.spin_once(node,timeout_sec=.02)
                except (subprocess.TimeoutExpired,OSError): report['paused_before_shutdown']=False
            if args.gui and process.poll() is None:
                try:
                    from pov_windows import close_simulator_gui
                    report['gui_close_requested']=close_simulator_gui(process)
                except (OSError,RuntimeError,subprocess.SubprocessError) as exc:
                    report['gui_close_error']=str(exc)
            if process.poll() is None:
                try:
                    stop=subprocess.run(['ign','service','-s','/server_control',
                        '--reqtype','ignition.msgs.ServerControl','--reptype','ignition.msgs.Boolean',
                        '--timeout','3000','--req','stop: true'],capture_output=True,text=True,timeout=5)
                    report['shutdown_via_service']='data: true' in stop.stdout
                    if report['shutdown_via_service']: process.wait(timeout=8)
                except (subprocess.TimeoutExpired,OSError): report['shutdown_via_service']=False
            if process.poll() is None: process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=12);report['shutdown_forced']=False
            except subprocess.TimeoutExpired:
                os.killpg(process.pid,signal.SIGKILL);process.wait();report['shutdown_forced']=True
            report['pov_cleanup_forced_groups']=stop_viewers(viewers)
            report['passed']=report['passed'] and not report['pov_cleanup_forced_groups']
            for viewer_log in viewer_logs:viewer_log.close()
            node.destroy_node();rclpy.try_shutdown()
    log_text=args.output.with_suffix('.log').read_text()
    report['shutdown_clean']=not report.get('shutdown_forced') and not any(s in log_text for s in ('Traceback','process has died','Errno::ESRCH'))
    report['passed']=report['passed'] and report['shutdown_clean']
    if args.vehicle_model!='ideal':report['passed']=report['passed'] and all(report.get(k,False) for k in ('sensor_only_control','referee_pose_isolated','sensor_contract_valid','estimated_state_available','dvl_calibration_valid','seven_thrusters')) and (args.surface_hold or report.get('thrusters_zero',False))
    report['tracking']=tracks
    required_drum={'blue_drum'}
    if args.extended and args.prefer_pinger:
        required_drum=set()
    elif args.prefer_pinger and args.fault=='none':
        controller_file=args.output.with_name(args.output.stem+'-controller.json')
        controller=json.loads(controller_file.read_text()) if controller_file.exists() else {}
        selected=controller.get('selected_drum')
        result=observed['result']
        points=result.get('score',{}).get('target_acquisition')
        if selected=='pinger':
            required_drum=set()
            proof=result.get('payload_in_pinger') and points==50 and acoustic['samples']>20 and acoustic['contract_valid']
        else:
            proof=selected=='blue' and result.get('payload_in_blue') and points==30
        proof=proof and not controller.get('grip_requested',True) and result.get('score',{}).get('target_reacquisition')==0
        report.update(selected_drum=selected,acoustics=acoustic,drop_verified=bool(proof))
        report['passed']=report['passed'] and bool(proof)
    if args.fault=='none':
        required={'navigation_gate','orange_flare','blue_flare','red_flare','yellow_flare'} | required_drum
        report['confirmed_all_targets']=required<=tracks.keys()
        report['passed']=report['passed'] and report['confirmed_all_targets']
    if args.extended and args.fault=='none':
        report['acoustics']=acoustic
        report['physical_retention']=payload_retained(observed['physics'], observed['result'])
        score=observed['result'].get('score',{})
        report['extended_proof']=report['physical_retention'] and (not args.prefer_pinger or (acoustic['samples']>20 and acoustic['contract_valid'])) and score.get('target_acquisition')==(50 if args.prefer_pinger else 30) and score.get('target_reacquisition')==60 and (args.edition!='2027' or observed['result'].get('target_zone_exited'))
        report['passed']=report['passed'] and report['extended_proof']
    if args.edition=='2027' and args.fault=='none':
        report['surfacing_square_verified']=observed['result'].get('score',{}).get('surfacing_square_bonus')==20 and 'surfacing_square' in tracks
        report['passed']=report['passed'] and report['surfacing_square_verified']
    report.update(observed)
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ('trajectory','commands','physics','estimates','sensors','dynamics','health','hold_status')},indent=2))
    raise SystemExit(0 if report['passed'] else 1)


if __name__=='__main__': main()
