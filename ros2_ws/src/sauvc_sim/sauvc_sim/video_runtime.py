"""ROS node for the SAUVC video mode. Inputs: /sauvc/state/odom (yaw, depth only). No DVL, no pose."""
import json,math,time
import rclpy
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from std_msgs.msg import String
from auv_autonomy.video_mission import VideoController,VideoParams
from auv_autonomy.geometry import wrap

SETTLE_S=2.  # valid estimate before diving (heading filter converged)


class VideoMission(Node):
    def __init__(self):
        super().__init__('sauvc_video_mission')
        for k,v in vars(VideoParams()).items():self.declare_parameter(k,float(v))
        self.controller=VideoController(VideoParams(**{k:self.get_parameter(k).value for k in vars(VideoParams())}))
        self.pose=None;self.valid=False;self.last_wall=0.;self.valid_since=None;self.t0=None;self.log=[];self.finished=False
        self.create_subscription(Odometry,'/sauvc/state/odom',self.odom,qos_profile_sensor_data)
        self.create_subscription(String,'/sauvc/state/health',self.health,10)
        self.cmd=self.create_publisher(Twist,'/sauvc/cmd_vel',10)
        self.state_pub=self.create_publisher(String,'/sauvc/qualification/state',10)
        self.create_timer(.05,self.tick)

    def odom(self,m):
        q=m.pose.pose.orientation;p=m.pose.pose.position
        self.pose=(0.,0.,p.z,math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z)))
        self.stamp=m.header.stamp.sec+m.header.stamp.nanosec*1e-9;self.last_wall=time.monotonic()

    def health(self,m):
        self.valid=json.loads(m.data).get('valid') is True
        if not self.valid:self.valid_since=None
        elif self.valid_since is None:self.valid_since=time.monotonic()

    def tick(self):
        c=self.controller;now=time.monotonic()
        if c.state=='WAIT_READY' and not(self.valid and self.pose and now-self.last_wall<.3 and now-(self.valid_since or now)>=SETTLE_S):
            self.state_pub.publish(String(data='WAIT'));return
        fresh=self.pose is not None and now-self.last_wall<.3 and self.valid
        if not fresh and c.state not in('DONE','ABORT','WAIT_READY'):c.change('ABORT',self.stamp,'stale_or_invalid_estimate')
        cmd=c.command(self.pose,self.stamp) if fresh or c.state in('DONE','ABORT') else (0.,0.,0.,0.)
        t=Twist();t.linear.x,t.linear.y,t.linear.z,t.angular.z=cmd;self.cmd.publish(t)
        self.state_pub.publish(String(data=c.state if c.state in('DONE','ABORT') else 'VIDEO_'+c.state))
        if self.t0 is None:self.t0=self.stamp
        self.log.append((round(self.stamp-self.t0,2),c.state,round(self.pose[2],3),round(self.pose[3],3)))
        if c.state in('DONE','ABORT') and not self.finished:
            self.finished=True
            self.get_logger().info('VIDEO_RESULT '+json.dumps(dict(state=c.state,reason=c.reason,history=c.history,track=self.log[::10])))
            self.get_logger().info('VIDEO_FINISHED');self.create_timer(.5,lambda:rclpy.shutdown())


def main():
    rclpy.init();node=VideoMission()
    try:rclpy.spin(node)
    except KeyboardInterrupt:pass
    finally:
        node.cmd.publish(Twist())
