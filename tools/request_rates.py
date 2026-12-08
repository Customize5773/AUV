"""Minta Pixhawk mengirim RAW_IMU 20 Hz dan SCALED_PRESSURE2 10 Hz (SET_MESSAGE_INTERVAL).

Stream default ArduSub ~2 Hz, lebih tua dari batas 0,25 s PixhawkSensorAdapter (hasil: stale_imu).
Tidak tersimpan (hilang saat reboot); tidak mengubah parameter, mode, arm, atau motor.
Jalankan sekali, lalu tools/sensor_adapter_passive.py.
"""
import argparse
import pathlib

RATES = (('RAW_IMU', 20), ('SCALED_PRESSURE2', 10))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('device')
    args = ap.parse_args()
    if not args.device.startswith('/dev/serial/by-id/') or not pathlib.Path(args.device).is_char_device():
        ap.error('need an existing /dev/serial/by-id/ device')
    from pymavlink import mavutil
    link = mavutil.mavlink_connection(args.device, baud=115200, autoreconnect=False)
    try:
        if link.wait_heartbeat(timeout=5) is None:
            ap.exit(1, 'no heartbeat\n')
        for name, hz in RATES:
            link.mav.command_long_send(link.target_system, link.target_component,
                                       mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL, 0,
                                       getattr(mavutil.mavlink, 'MAVLINK_MSG_ID_' + name), int(1e6 / hz), 0, 0, 0, 0, 0)
            ack = link.recv_match(type='COMMAND_ACK', blocking=True, timeout=2)
            print(name, hz, 'Hz:', 'ACCEPTED' if ack and ack.result == 0 else f'result={getattr(ack, "result", "no ack")}')
    finally:
        link.close()


if __name__ == '__main__':
    main()
