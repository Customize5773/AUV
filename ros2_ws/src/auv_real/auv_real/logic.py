"""Logika murni kapal asli (tanpa rclpy), dipakai node ROS 2 dan dites di laptop.

Memakai ulang auv_autonomy yang sudah lulus uji kolam 29 Des: stick(), depth_stick(), heading_stick(),
slew(), Qualifier, Tracker. Node hanya mengalirkan topic.
"""
import math
import os
import sys

# ponytail: repo di ~/AUV pada laptop dan Jetson; ganti dengan paket terpasang bila letak repo berubah
sys.path.insert(0, os.path.expanduser(os.environ.get('AUV_AUTONOMY', '~/AUV/autonomy')))

from auv_autonomy.control import Command, Detection, FlareBumper, Params, Qualifier  # noqa: E402
from auv_autonomy.pixhawk_link import (DEPTH_DEADBAND, DEPTH_KP, DEPTH_SLEW, DEPTH_Z_MAX, DEPTH_Z_MIN,  # noqa: E402
                                       HEADING_DEADBAND, HEADING_KP, HEADING_R_MAX, NEUTRAL, Y_FROM, R_FROM,
                                       depth_stick, heading_stick, slew, stick, wrap)

CMD_STALE_S = 0.5      # /auv/cmd_vel lebih tua -> netral (sama dengan STALE_S PixhawkLink)
SENSOR_STALE_S = 1.0


def nan_none(v):
    return None if v is None or not math.isfinite(v) else float(v)


class StickMixer:
    """Setpoint -> MANUAL_CONTROL (x, y, z, r), sama dengan PixhawkLink._compute."""

    def __init__(self, period=1 / 20):
        self.period, self.z_sent = period, 500.0

    def compute(self, now, cmd, cmd_time, depth_target, depth, depth_time, push, heading_target, yaw, yaw_time):
        """cmd = (forward, lateral, yaw) fraksi -1..1. push > 0 = dorongan z tetap (menyelam)."""
        if cmd is None or now - cmd_time > CMD_STALE_S:
            self.z_sent = 500.0
            return NEUTRAL
        x, y, z, r = stick(*cmd)
        if depth_target is not None:
            z = 500
            if depth is not None and now - depth_time < SENSOR_STALE_S:
                lo, hi = (push, push) if push > 0 else (DEPTH_Z_MIN, DEPTH_Z_MAX)
                z = depth_stick(depth_target - depth, DEPTH_DEADBAND, DEPTH_KP, lo, hi)
        if heading_target is not None:
            turn = 0
            if yaw is not None and now - yaw_time < SENSOR_STALE_S:
                turn = heading_stick(wrap(heading_target - yaw), HEADING_DEADBAND, HEADING_KP, HEADING_R_MAX)
            if Y_FROM[0] == 'yaw':
                y = Y_FROM[1] * turn
            else:
                r = R_FROM[1] * turn
        self.z_sent = 500.0 if z == 500 else slew(self.z_sent, z, DEPTH_SLEW * self.period)
        return (int(x), int(y), int(round(self.z_sent)), int(r))


class Mission:
    """Switch ON (run naik) -> DIVE (dorongan tetap) -> QUAL (Qualifier) -> DONE/ABORT -> finished."""

    def __init__(self, depth=.5, dive_push=380., dive_timeout=20., pass_s=4., params=Params(), leg_s=90., turn_s=25.,
                 task='qual', order=('red_flare', 'yellow_flare', 'blue_flare')):
        if task not in ('qual', 'flare'):
            raise ValueError("task harus 'qual' atau 'flare'")
        self.task, self.order = task, tuple(order)
        self.depth, self.dive_push, self.dive_timeout, self.pass_s, self.params = depth, dive_push, dive_timeout, pass_s, params
        self.leg_s, self.turn_s = leg_s, turn_s  # kalibrasi kolam: turn_s ~ 180 deg / laju putar asli
        self.phase, self.qual, self.t0 = 'IDLE', None, 0.

    def step(self, now, running, depth, heading, detections, det_age):
        """-> dict(cmd=(f, l, y), depth_target, push, heading_target, finished, state)."""
        idle = dict(cmd=(0., 0., 0.), depth_target=None, push=0., heading_target=None, finished=False)
        if not running:
            self.phase = 'IDLE'
            return dict(idle, state='IDLE')
        if self.phase == 'IDLE':
            self.phase, self.t0 = 'DIVE', now
            self.qual = (Qualifier(self.params, pass_s=self.pass_s, leg_s=self.leg_s, turn_s=self.turn_s) if self.task == 'qual'
                         else FlareBumper(self.order, speed=self.params.speed))
        if self.phase == 'DIVE':
            # lepas 0,15 m sebelum target: momentum (kolam 29 Des lewat 0,34 m)
            if (depth is not None and depth > self.depth - .15) or now - self.t0 > self.dive_timeout:
                self.phase = 'QUAL'
            else:
                return dict(idle, depth_target=self.depth, push=self.dive_push, state='DIVE')
        if self.phase == 'QUAL':
            cmd, heading_target = self.qual.step(detections, det_age, heading, now)
            out = dict(idle, cmd=(cmd.forward, cmd.lateral, cmd.yaw), depth_target=self.depth,
                       heading_target=heading_target, state=f'{self.task.upper()}:{self.qual.state}:{self.qual.passes}')
            if self.qual.state in ('DONE', 'ABORT'):
                self.phase = 'END'
                out['finished'] = True
            return out
        return dict(idle, depth_target=self.depth, finished=True, state='END')


def detections_from(items):
    return [Detection(d['label'], float(d['x']), float(d['width']), float(d.get('score', 1.)), float(d.get('h', 0.))) for d in items]


__all__ = ['Command', 'Mission', 'StickMixer', 'NEUTRAL', 'nan_none', 'detections_from']
