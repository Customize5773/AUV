import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from auv_autonomy import pixhawk_link  # noqa: E402
from auv_autonomy.pixhawk_link import (PixhawkLink, start_log, depth_stick, heading_stick,  # noqa: E402
                                       NEUTRAL, SEND_HZ)


def fake_pymavlink(*modes):
    """Heartbeat = string mode berurutan; recv_match memperbarui flightmode seperti pymavlink."""
    queue, link = list(modes), mock.MagicMock()
    link.message_hooks = []

    def recv(type=None, blocking=False, timeout=None):
        if not queue:
            time.sleep(min(timeout or 0, .005))
            return None
        item = queue.pop(0)
        msg = mock.MagicMock()
        if isinstance(item, str):
            link.flightmode = item
            msg.mode, msg.get_type.return_value = item, 'HEARTBEAT'
            msg.get_srcSystem.return_value, msg.base_mode = link.target_system, 0
        else:  # (jenis, atribut)
            msg.get_type.return_value = item[0]
            for k, v in item[1].items():
                setattr(msg, k, v)
        return msg

    link.recv_match, link.wait_heartbeat = recv, lambda timeout: recv()
    link.mode_mapping.return_value = {'ALT_HOLD': 2, 'MANUAL': 19}
    util = types.SimpleNamespace(mavlink=mock.MagicMock(), mode_string_v10=lambda m: m.mode,
                                 mavlink_connection=lambda *a, **k: link)
    return mock.patch.dict(sys.modules, {'pymavlink': types.SimpleNamespace(mavutil=util)}), link, queue


def sticks(link):
    return [c.args[1:5] for c in link.mav.manual_control_send.call_args_list]


class T(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        lock = mock.patch.object(pixhawk_link, 'LOCK_PATH', str(Path(d.name) / 'lock'))
        lock.start()
        self.addCleanup(lock.stop)

    def test_default_switches_to_alt_hold(self):
        patch, link, _ = fake_pymavlink('MANUAL', 'ALT_HOLD')
        with patch:
            PixhawkLink(log=False).close()
        link.set_mode.assert_called_once_with(2)

    def test_required_mode_is_checked_not_changed(self):
        patch, link, _ = fake_pymavlink('ALT_HOLD')
        with patch, self.assertRaises(RuntimeError):
            PixhawkLink(required_mode='MANUAL', log=False)
        link.set_mode.assert_not_called()

    def test_mode_change_seen_by_io_thread(self):
        patch, link, queue = fake_pymavlink('ALT_HOLD')
        with patch:
            p = PixhawkLink(log=False)
            queue.append('MANUAL')  # mis. failsafe / pilot ganti mode
            end = time.monotonic() + 1
            while p.heartbeat_status()['mode'] != 'MANUAL' and time.monotonic() < end:
                time.sleep(.01)
            p.close()
        self.assertEqual(p.heartbeat_status()['mode'], 'MANUAL')

    def test_fixed_rate_while_caller_idle_then_neutral_when_stale(self):
        patch, link, _ = fake_pymavlink('ALT_HOLD')
        with patch:
            p = PixhawkLink(log=False)
            p.send((200, 0, 500, 0), period=0)       # pemanggil lalu diam
            time.sleep(.3)
            fresh = sticks(link)
            time.sleep(pixhawk_link.STALE_S + .2)
            p.close()
        self.assertGreaterEqual(fresh.count((200, 0, 500, 0)), int(.3 * SEND_HZ) - 2)
        self.assertEqual(sticks(link)[-1], NEUTRAL)  # basi -> netral

    def test_second_instance_refused_and_lock_released_on_close(self):
        patch, _, queue = fake_pymavlink('ALT_HOLD')
        with patch:
            first = PixhawkLink(log=False)
            with self.assertRaisesRegex(RuntimeError, 'PixhawkLink lain'):
                PixhawkLink(log=False)
            first.close()
            queue.append('ALT_HOLD')
            PixhawkLink(log=False).close()

    def test_targets_use_sticks_only(self):
        patch, link, queue = fake_pymavlink('ALT_HOLD')
        with patch:
            p = PixhawkLink(log=False)
            queue += [('GLOBAL_POSITION_INT', {'relative_alt': -200}), ('ATTITUDE', {'yaw': 0.})]
            end = time.monotonic() + 1
            while p.depth() is None and time.monotonic() < end:
                time.sleep(.01)
            for _ in range(10):  # 1 s: slew z sampai penuh
                p.send_auto(surge=.2, heading_target=90., depth_target=.6)
                time.sleep(.1)
            last = sticks(link)[-1]
            p.close()
        link.mav.set_attitude_target_send.assert_not_called()
        link.mav.set_position_target_global_int_send.assert_not_called()
        x, y, z, r = last
        self.assertEqual(x, 100)
        self.assertLess(z, 500)   # terlalu dangkal -> turun
        yaw_ch = y if pixhawk_link.Y_FROM[0] == 'yaw' else r
        self.assertGreater(yaw_ch * (pixhawk_link.Y_FROM[1] if pixhawk_link.Y_FROM[0] == 'yaw' else pixhawk_link.R_FROM[1]), 0)  # kanan -> putar kanan di kanal yaw mixer
        self.assertEqual(r if yaw_ch is y else y, 0)  # tidak bocor ke geser samping

    def test_outer_loop_signs_and_deadband(self):
        self.assertEqual(depth_stick(.02), 500)
        self.assertLess(depth_stick(.5), 500 - pixhawk_link.DEPTH_Z_MIN + 1)
        self.assertGreater(depth_stick(-.5), 500)
        self.assertEqual(depth_stick(5.), 500 - pixhawk_link.DEPTH_Z_MAX)
        self.assertEqual(heading_stick(2.), 0)
        self.assertGreater(heading_stick(30.), 0)
        self.assertEqual(heading_stick(-179.), -pixhawk_link.HEADING_R_MAX)

    def test_tlog_records_both_directions_over_udp(self):
        try:
            from pymavlink import mavutil
        except ImportError:
            self.skipTest('pymavlink tidak terpasang')
        with tempfile.TemporaryDirectory() as d:
            link = mavutil.mavlink_connection('udpin:127.0.0.1:0')
            peer = mavutil.mavlink_connection('udpout:127.0.0.1:%d' % link.port.getsockname()[1])
            path = start_log(link, Path(d) / 'a.tlog')
            peer.mav.statustext_send(6, b'masuk')
            self.assertIsNotNone(link.recv_match(blocking=True, timeout=2))
            link.mav.heartbeat_send(6, 8, 0, 0, 0)
            link.tlog.close(); link.close(); peer.close()
            log = mavutil.mavlink_connection(str(path))
            kinds = [m.get_type() for m in iter(log.recv_match, None)]
            log.close()
        self.assertEqual(kinds, ['STATUSTEXT', 'HEARTBEAT'])


if __name__ == '__main__': unittest.main()
