import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from auv_autonomy.pixhawk_link import PixhawkLink, start_log  # noqa: E402


def fake_pymavlink(*modes):
    """Heartbeat = string mode berurutan; recv_match memperbarui flightmode seperti pymavlink."""
    queue, link = list(modes), mock.MagicMock()

    def recv(type=None, blocking=False, timeout=None):
        if not queue:
            return None
        link.flightmode = queue.pop(0)
        msg = mock.MagicMock()
        msg.mode, msg.get_type.return_value = link.flightmode, 'HEARTBEAT'
        return msg

    link.recv_match, link.wait_heartbeat = recv, lambda timeout: recv()
    link.mode_mapping.return_value = {'ALT_HOLD': 2, 'MANUAL': 19}
    util = types.SimpleNamespace(mavlink=mock.MagicMock(), mode_string_v10=lambda m: m.mode,
                                 mavlink_connection=lambda *a, **k: link)
    return mock.patch.dict(sys.modules, {'pymavlink': types.SimpleNamespace(mavutil=util)}), link, queue


class T(unittest.TestCase):
    def test_default_switches_to_alt_hold(self):
        patch, link, _ = fake_pymavlink('MANUAL', 'ALT_HOLD')
        with patch:
            PixhawkLink(log=False)
        link.set_mode.assert_called_once_with(2)

    def test_required_mode_is_checked_not_changed(self):
        patch, link, _ = fake_pymavlink('ALT_HOLD')
        with patch, self.assertRaises(RuntimeError):
            PixhawkLink(required_mode='MANUAL', log=False)
        link.set_mode.assert_not_called()

    def test_neutral_loop_sees_mode_change(self):
        patch, link, queue = fake_pymavlink('ALT_HOLD')
        with patch:
            p = PixhawkLink(log=False)
        queue.append('MANUAL')  # mis. failsafe / pilot ganti mode
        p.send_neutral()
        self.assertEqual(link.flightmode, 'MANUAL')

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
