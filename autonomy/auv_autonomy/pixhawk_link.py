"""Kirim perintah gerak ke ArduSub lewat MANUAL_CONTROL (seperti joystick). Pixhawk yang mencampur ke 7 motor.

Tidak mengubah mode atau parameter: mode harus sudah MANUAL. Bila MANUAL_CONTROL berhenti datang,
failsafe pilot input ArduSub menetralkan motor. Dipakai autonomy/run.py dan tools/motion_bench.py.
"""
import pathlib
import time

MAX_STICK = 300          # dari 1000: batas keras kekuatan stick
NEUTRAL = (0, 0, 500, 0)  # x, y, z, r; z 500 = throttle vertikal netral


# Kalibrasi mixer firmware CUSTOM_7T (uji darat 10 Des 2026, kapal diikat):
#   MANUAL_CONTROL y (+) -> kapal PUTAR searah jarum jam;  r (+) -> kapal SWAY ke KANAN
#   (dicek per motor: sway kanan = motor 1 mundur, 2 maju, 3 maju, 4 mundur).
# Firmware menukar sumbu sway/yaw. Dikoreksi di sini, Pixhawk tidak diubah.
# Bila firmware dibetulkan, kembalikan ke Y_FROM, R_FROM = ('lateral', 1), ('yaw', 1).
Y_FROM, R_FROM = ('yaw', 1), ('lateral', 1)


def stick(forward=0., lateral=0., yaw=0., vertical=0., limit=MAX_STICK):
    """Gerak yang diinginkan (fraksi -1..1; lateral + = kanan, yaw + = searah jarum jam) -> (x, y, z, r)
    MANUAL_CONTROL sesuai kalibrasi mixer di atas, dibatasi +-limit (default MAX_STICK untuk autonomy)."""
    c = lambda v: int(max(-limit, min(limit, round(v * 1000))))
    want = dict(lateral=lateral, yaw=yaw)
    return (c(forward), c(Y_FROM[1] * want[Y_FROM[0]]), 500 + c(vertical) // 2, c(R_FROM[1] * want[R_FROM[0]]))


class PixhawkLink:
    def __init__(self, device):
        if not device.startswith('/dev/serial/by-id/') or not pathlib.Path(device).is_char_device():
            raise ValueError('need an existing /dev/serial/by-id/ device')
        from pymavlink import mavutil
        self.M, self.armed = mavutil.mavlink, False
        self.link = mavutil.mavlink_connection(device, baud=115200, autoreconnect=False)
        hb = self.link.wait_heartbeat(timeout=5)
        if hb is None:
            raise RuntimeError('no heartbeat')
        mode = mavutil.mode_string_v10(hb)
        if mode != 'MANUAL':
            raise RuntimeError(f'mode Pixhawk {mode}, harus MANUAL (alat tidak mengubah mode)')

    def send(self, xyzr, on_servo=None, period=.1):
        """Satu siklus: heartbeat GCS + MANUAL_CONTROL, lalu baca pesan selama `period` detik."""
        M = self.M
        self.link.mav.heartbeat_send(M.MAV_TYPE_GCS, M.MAV_AUTOPILOT_INVALID, 0, 0, 0)
        self.link.mav.manual_control_send(self.link.target_system, *xyzr, 0)
        stop = time.monotonic() + period
        while time.monotonic() < stop:
            o = self.link.recv_match(type=['STATUSTEXT', 'SERVO_OUTPUT_RAW'], blocking=True, timeout=.05)
            if o and o.get_type() == 'STATUSTEXT':
                print('  pixhawk:', o.text, flush=True)
            elif o and on_servo:
                on_servo([getattr(o, f'servo{i}_raw') for i in range(1, 8)])

    def hold(self, xyzr, seconds, on_servo=None):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.send(xyzr, on_servo)

    def arm(self):
        self.hold(NEUTRAL, 1)  # stick netral dulu: ArduSub menolak arm bila throttle tidak netral
        self._arm(1)
        self.armed = True
        self.hold(NEUTRAL, 1.5)

    def disarm(self):
        """Selalu dipanggil di finally. Kembalikan True bila terkonfirmasi."""
        if not self.armed:
            return True
        self.hold(NEUTRAL, .5)
        ok = self._arm(0)
        print('disarm:', 'ACCEPTED' if ok else 'PERINGATAN: tidak terkonfirmasi, putus daya/kill fisik sekarang', flush=True)
        return ok

    def _arm(self, value):
        M = self.M
        self.link.mav.command_long_send(self.link.target_system, self.link.target_component,
                                        M.MAV_CMD_COMPONENT_ARM_DISARM, 0, value, 0, 0, 0, 0, 0, 0)
        ack = self.link.recv_match(type='COMMAND_ACK', blocking=True, timeout=3)
        return bool(ack and ack.command == M.MAV_CMD_COMPONENT_ARM_DISARM and ack.result == 0)

    def close(self):
        self.link.close()
