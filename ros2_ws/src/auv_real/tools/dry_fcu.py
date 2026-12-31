#!/usr/bin/env python3
# Jalankan: cd ~/AUV/ros2_ws && bash tools/ros.sh python src/auv_real/tools/dry_fcu.py
# (setelah build auv_real; butuh mavros_msgs). DUR=detik, default 60.
import os, sys
sys.path.insert(0, os.path.expanduser(os.environ.get('AUV_AUTONOMY', '~/AUV/autonomy')))
"""Uji kering auv_real: FCU palsu (MAVROS topik/servis) + saklar palsu ON. Tanpa Pixhawk."""
import json, time, threading, collections
import auv_autonomy.arm_switch as sw
sw.read_switch = lambda: True
import rclpy
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from std_msgs.msg import Float64, String
from mavros_msgs.msg import State, ManualControl
from mavros_msgs.srv import CommandBool
from auv_real.pixhawk_node import PixhawkNode
from auv_real.mission_node import MissionNode

class FCU(Node):
    def __init__(s):
        super().__init__('fake_fcu'); s.armed=False; s.depth=0.; s.hdg=90.; s.last=(0,0,500,0); s.t0=time.monotonic()
        s.p_state=s.create_publisher(State,'/mavros/state',10)
        s.p_alt=s.create_publisher(Float64,'/mavros/global_position/rel_alt',qos_profile_sensor_data)
        s.p_hdg=s.create_publisher(Float64,'/mavros/global_position/compass_hdg',qos_profile_sensor_data)
        s.p_det=s.create_publisher(String,'/auv/detections',qos_profile_sensor_data)
        s.create_service(CommandBool,'/mavros/cmd/arming',s.arm)
        s.create_subscription(ManualControl,'/mavros/manual_control/send',lambda m:setattr(s,'last',(m.x,m.y,m.z,m.r)),10)
        s.create_subscription(String,'/auv/state',lambda m:setattr(s,'mstate',m.data),10); s.mstate='?'
        s.log=collections.Counter(); s.create_timer(.05,s.tick)
    def arm(s,req,res): s.armed=req.value; res.success=True; return res
    def tick(s):
        dt=.05; t=time.monotonic()-s.t0; x,y,z,r=s.last
        if s.armed: s.depth=max(0.,s.depth+(500-z)/500*.5*dt); s.hdg=(s.hdg+y/1000*100*dt)%360
        st=State(); st.mode='ALT_HOLD'; st.armed=s.armed; st.connected=True; s.p_state.publish(st)
        s.p_alt.publish(Float64(data=-(s.depth+.6)))  # baro geser 0,6 m
        s.p_hdg.publish(Float64(data=s.hdg))
        dets=[dict(label='gate',x=0.,width=1920.,score=.9)] if (8<t<18 or 34<t<44) else []
        s.p_det.publish(String(data=json.dumps(dict(stamp=time.monotonic(),dets=dets))))
        key=(s.mstate, s.armed); s.log[key]+=1
        if int(t/.05)%20==0: print(f't={t:5.1f} state={s.mstate:8s} armed={s.armed} depth={s.depth:.2f} hdg={s.hdg:6.1f} stick={tuple(int(v) for v in s.last)}',flush=True)

rclpy.init(args=['--ros-args','-p','send:=true','-p','depth:=0.5'])
nodes=[FCU(),PixhawkNode(),MissionNode()]
ex=MultiThreadedExecutor(); [ex.add_node(n) for n in nodes]
end=time.monotonic()+float(__import__('os').environ.get('DUR','60'))
while time.monotonic()<end and rclpy.ok(): ex.spin_once(timeout_sec=.05)
print('ringkas', dict(nodes[0].log))
