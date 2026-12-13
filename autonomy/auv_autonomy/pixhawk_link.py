
"""Kirim perintah gerak ke ArduSub lewat MANUAL_CONTROL."""

import time

MAX_STICK = 300
NEUTRAL = (0, 0, 500, 0)

Y_FROM, R_FROM = ('yaw', 1), ('lateral', 1)


def stick(forward=0., lateral=0., yaw=0., vertical=0., limit=MAX_STICK):

    def convert(value):
        return int(max(-limit, min(limit, round(value * 1000))))

    want = {
        "lateral": lateral,
        "yaw": yaw
    }

    return (
        convert(forward),
        convert(Y_FROM[1] * want[Y_FROM[0]]),
        500 + convert(vertical) // 2,
        convert(R_FROM[1] * want[R_FROM[0]])
    )


def start_log(link, log=True):
    """Rekam .tlog dua arah: pesan dari Pixhawk + perintah yang dikirim skrip.

    log=True -> ~/AUV/logs/<skrip>-<waktu>.tlog. Baca dengan tools/tlog_report.py.
    """
    import pathlib
    import struct
    import sys

    if log is True:
        name = pathlib.Path(sys.argv[0]).stem or 'link'
        log = pathlib.Path.home() / 'AUV/logs' / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}.tlog"

    log = pathlib.Path(log)
    log.parent.mkdir(parents=True, exist_ok=True)
    link.setup_logfile(str(log), 'wb')

    def sent(msg, *_):
        # Format tlog sama dengan pesan masuk: timestamp usec big-endian + paket MAVLink.
        link.logfile.write(struct.pack('>Q', int(time.time() * 1e6)) + msg.get_msgbuf())

    link.mav.set_send_callback(sent)
    print('LOG:', log, flush=True)
    return log


class PixhawkLink:

    def __init__(self, device='udpin:127.0.0.1:14551', log=True):

        from pymavlink import mavutil

        self.M = mavutil.mavlink
        self.armed = False

        if device.startswith('/dev/serial/'):

            self.link = mavutil.mavlink_connection(
                device,
                baud=115200,
                autoreconnect=False
            )

        elif device.startswith('udpin:'):

            self.link = mavutil.mavlink_connection(
                device,
                autoreconnect=False
            )

        else:
            raise ValueError(
                'device harus berupa udpin:host:port atau perangkat serial'
            )

        if log:
            self.log_path = start_log(self.link, log)

        hb = self.link.wait_heartbeat(timeout=5)

        if hb is None:
            raise RuntimeError('no heartbeat')

        mode = mavutil.mode_string_v10(hb)

        if mode != 'ALT_HOLD':

            print(f'Mengubah mode {mode} -> ALT_HOLD', flush=True)

            self.link.set_mode('ALT_HOLD')

            deadline = time.monotonic() + 5

            while time.monotonic() < deadline:

                hb = self.link.recv_match(
                    type='HEARTBEAT',
                    blocking=True,
                    timeout=1
                )

                if hb and mavutil.mode_string_v10(hb) == 'ALT_HOLD':
                    break

            else:
                raise RuntimeError(
                    'Gagal mengubah mode Pixhawk ke DEPTH HOLD'
                )

        print(
            'MODE AKTIF:',
            mavutil.mode_string_v10(hb),
            flush=True
        )

    # ========================================================
    # DEPTH
    # ========================================================

    def set_depth_target(self, depth_m):

        import math

        if not math.isfinite(depth_m) or depth_m < 0:
            raise ValueError("depth_m harus berupa angka >= 0")

        if self.link.flightmode != 'ALT_HOLD':
            raise RuntimeError(
                "Pixhawk harus berada di mode DEPTH HOLD"
            )

        altitude = -float(depth_m)

        type_mask = (
            (1 << 3) | (1 << 4) | (1 << 5) |
            (1 << 6) | (1 << 7) | (1 << 8) |
            (1 << 10) | (1 << 11)
        )

        self.link.mav.set_position_target_global_int_send(
            0,
            self.link.target_system,
            self.link.target_component,
            self.M.MAV_FRAME_GLOBAL_RELATIVE_ALT_INT,
            type_mask,
            0, 0,
            altitude,
            0, 0, 0,
            0, 0, 0,
            0, 0
        )

        print(
            f"DEPTH TARGET DIKIRIM: {depth_m:.2f} m",
            flush=True
        )

    # ========================================================
    # HEADING
    # ========================================================

    def get_heading(self, timeout=2):

        import math

        msg = self.link.recv_match(
            type='ATTITUDE',
            blocking=True,
            timeout=timeout
        )

        if msg is None:
            raise RuntimeError("Data ATTITUDE tidak diterima")

        return math.degrees(msg.yaw) % 360.0

    def send_heading_target(self, heading_deg):

        import math

        if not math.isfinite(heading_deg) or not 0 <= heading_deg < 360:
            raise ValueError(
                "heading harus berada pada rentang 0..359.99 derajat"
            )

        if self.link.flightmode != 'ALT_HOLD':
            raise RuntimeError(
                "Pixhawk harus berada di mode DEPTH HOLD"
            )

        yaw = math.radians(heading_deg)

        q = [
            math.cos(yaw / 2),
            0.0,
            0.0,
            math.sin(yaw / 2)
        ]

        type_mask = 0x47

        self.link.mav.heartbeat_send(
            self.M.MAV_TYPE_GCS,
            self.M.MAV_AUTOPILOT_INVALID,
            0, 0, 0
        )

        self.link.mav.manual_control_send(
            self.link.target_system,
            *NEUTRAL,
            0
        )

        self.link.mav.set_attitude_target_send(
            int(time.monotonic() * 1000) & 0xFFFFFFFF,
            self.link.target_system,
            self.link.target_component,
            type_mask,
            q,
            0.0, 0.0, 0.0,
            0.5
        )

    # ========================================================
    # MANUAL CONTROL
    # ========================================================

    def send(self, xyzr, on_servo=None, period=.1):

        self.link.mav.heartbeat_send(
            self.M.MAV_TYPE_GCS,
            self.M.MAV_AUTOPILOT_INVALID,
            0, 0, 0
        )

        self.link.mav.manual_control_send(
            self.link.target_system,
            *xyzr,
            0
        )

        stop = time.monotonic() + period

        while time.monotonic() < stop:

            msg = self.link.recv_match(
                type=['STATUSTEXT', 'SERVO_OUTPUT_RAW'],
                blocking=True,
                timeout=.05
            )

            if msg and msg.get_type() == 'STATUSTEXT':

                print(
                    '  pixhawk:',
                    msg.text,
                    flush=True
                )

            elif msg and on_servo:

                on_servo([
                    getattr(msg, f'servo{i}_raw')
                    for i in range(1, 8)
                ])

    def hold(self, xyzr, seconds, on_servo=None):

        end = time.monotonic() + seconds

        while time.monotonic() < end:
            self.send(xyzr, on_servo)

    # ========================================================
    # ARM / DISARM
    # ========================================================

    def arm(self):

        self.hold(NEUTRAL, 1)

        if not self._arm(1):

            self.armed = False

            raise RuntimeError(
                "ARM DITOLAK oleh Pixhawk"
            )

        self.armed = True

        self.hold(NEUTRAL, 1.5)

    def disarm(self):

        if not self.armed:
            return True

        self.hold(NEUTRAL, 0.5)

        ok = self._arm(0)

        if ok:

            self.armed = False

            print(
                "DISARM: ACCEPTED",
                flush=True
            )

        else:

            print(
                "PERINGATAN: DISARM tidak terkonfirmasi. "
                "Gunakan kill fisik jika diperlukan.",
                flush=True
            )

        return ok

    def _arm(self, value):

        M = self.M

        self.link.mav.command_long_send(
            self.link.target_system,
            self.link.target_component,
            M.MAV_CMD_COMPONENT_ARM_DISARM,
            0,
            value, 0, 0, 0, 0, 0, 0
        )

        print(
            "Menunggu respons ARM dari Pixhawk...",
            flush=True
        )

        deadline = time.monotonic() + 5
        ack_result = None

        while time.monotonic() < deadline:

            msg = self.link.recv_match(
                type=['COMMAND_ACK', 'STATUSTEXT'],
                blocking=True,
                timeout=0.5
            )

            if msg is None:
                continue

            if msg.get_type() == 'STATUSTEXT':

                print(
                    "PIXHAWK:",
                    msg.text,
                    flush=True
                )

            elif (
                msg.get_type() == 'COMMAND_ACK'
                and msg.command == M.MAV_CMD_COMPONENT_ARM_DISARM
            ):

                ack_result = msg.result

                print(
                    f"ARM ACK: result={ack_result}",
                    flush=True
                )

                break

        if ack_result is None:

            print(
                "ARM ACK: TIMEOUT",
                flush=True
            )

            return False

        return ack_result == M.MAV_RESULT_ACCEPTED

    # ========================================================
    # CLOSE
    # ========================================================

    def close(self):
        if getattr(self.link, 'logfile', None):
            self.link.logfile.close()
        self.link.close()
