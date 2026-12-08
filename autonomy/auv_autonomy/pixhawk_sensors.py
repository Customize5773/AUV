"""Pixhawk MAVLink messages -> /sauvc/sensors packet. Receive-only: this module has no way to transmit.

Messages are duck-typed (get_type() + fields), so pymavlink objects and test fakes both work.
Units: RAW/SCALED_IMU gyro mrad/s, accel mG, mag mGauss; SCALED_PRESSURE2 press_abs hPa.
Frame: Pixhawk is FRD, the estimator expects FLU -> flip y and z (frame_flip, calibrate on the bench).
"""
import math

G = 9.80665
MAX_AGE = .25
# Satu IMU saja: RAW_IMU (IMU utama) dan SCALED_IMU2 (IMU kedua) adalah sensor fisik berbeda;
# mencampurnya membuat bias gyro/accel melompat antar sampel.
IMU = ('RAW_IMU',)


class PixhawkSensorAdapter:
    def __init__(self, max_age=MAX_AGE, frame_flip=(1, -1, -1), allow_internal_pressure=False):
        self.max_age, self.flip = max_age, frame_flip
        self.pressure_types = ('SCALED_PRESSURE2',) + (('SCALED_PRESSURE',) if allow_internal_pressure else ())
        self.imu = None
        self.pressure = None
        self.reason = 'waiting_sensors'

    def ingest(self, msg, now):
        kind = msg.get_type()
        try:
            if kind in IMU:
                self.imu = (now, self._imu(msg))
            elif kind in self.pressure_types:
                p = float(msg.press_abs) * 100.
                if not math.isfinite(p) or not 90000 < p < 250000:
                    raise ValueError('pressure out of range')
                self.pressure = (now, p)
        except (ValueError, TypeError, AttributeError):
            self.reason = 'invalid_' + kind  # keep the previous sample; it will age out

    def _imu(self, m):
        gyro = [m.xgyro * 1e-3, m.ygyro * 1e-3, m.zgyro * 1e-3]
        accel = [m.xacc * 1e-3 * G, m.yacc * 1e-3 * G, m.zacc * 1e-3 * G]
        mag = [m.xmag * .1, m.ymag * .1, m.zmag * .1]  # mGauss -> uT
        if not all(math.isfinite(v) for v in gyro + accel + mag) or not 5 < math.sqrt(sum(v * v for v in mag)) < 100:
            raise ValueError('imu out of range')
        f = self.flip
        return {k: [a * b for a, b in zip(v, f)] for k, v in (('gyro', gyro), ('accel', accel), ('mag', mag))}

    def packet(self, now):
        """Packet for the estimator, or None (with self.reason) if any input is missing or stale. No dvl key."""
        for name, s in (('imu', self.imu), ('pressure', self.pressure)):
            if s is None:
                self.reason = 'missing_' + name; return None
            if now - s[0] > self.max_age:
                self.reason = 'stale_' + name; return None
        self.reason = ''
        return dict(time=now, pressure_pa=self.pressure[1], **self.imu[1])
