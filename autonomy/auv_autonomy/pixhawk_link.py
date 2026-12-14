
"""Komunikasi MAVLink dengan Pixhawk untuk kontrol otomatis AUV."""

import math
import pathlib
import struct
import sys
import time


# ============================================================
# KONFIGURASI
# ============================================================

MAX_CONTROL = 500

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

DEFAULT_DEVICE = "udpin:127.0.0.1:14551"

CONTROL_PERIOD = 0.1


# ============================================================
# LOG MAVLINK
# ============================================================

def start_log(link, log=True):

    if log is True:
        name = pathlib.Path(sys.argv[0]).stem or "link"
        log = (
            pathlib.Path.home()
            / "AUV/logs"
            / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}.tlog"
        )

    log = pathlib.Path(log)
    log.parent.mkdir(parents=True, exist_ok=True)

    # Bukan link.setup_logfile(): pymavlink tidak menulis pesan masuk untuk UDP (mavudp.recv_msg),
    # sedangkan serial menulisnya sendiri (bakal ganda). Hook dipanggil untuk semua jenis koneksi.
    link.tlog = log.open("wb")

    def write(msg):
        link.tlog.write(
            struct.pack(">Q", int(time.time() * 1e6))
            + msg.get_msgbuf()
        )

    def received(_, msg):
        if msg.get_type() != "BAD_DATA":
            write(msg)

    link.message_hooks.append(received)
    link.mav.set_send_callback(lambda msg, *_: write(msg))

    print("LOG:", log, flush=True)

    return log


# ============================================================
# PIXHAWK LINK
# ============================================================

class PixhawkLink:

    def __init__(self, device=DEFAULT_DEVICE, required_mode=None, log=True):
        """required_mode=None: pindahkan ke ALT_HOLD. Selain itu mode harus sudah sesuai."""
        from pymavlink import mavutil
        self.mavutil = mavutil

        self.M = mavutil.mavlink
        self.armed = False

        serial = {"baud": 115200} if device.startswith("/dev/serial/") else {}
        self.link = mavutil.mavlink_connection(
            device,
            autoreconnect=False,
            **serial
        )

        if log:
            self.log_path = start_log(self.link, log)

        hb = self.link.wait_heartbeat(timeout=10)
        if hb is None:
            raise RuntimeError("No heartbeat from Pixhawk")

        mode = mavutil.mode_string_v10(hb)
        if required_mode is None:
            if mode != "ALT_HOLD" and not self.set_mode("ALT_HOLD"):
                raise RuntimeError("Gagal mengubah mode Pixhawk ke ALT_HOLD")
        elif mode != required_mode:
            raise RuntimeError(
                f"Mode Pixhawk {mode}, harus {required_mode}"
            )

    # ========================================================
    # VALIDASI MODE
    # ========================================================

    def poll(self):
        """Baca semua pesan masuk; flightmode dan motors_armed() hanya berubah saat dibaca."""
        while True:
            msg = self.link.recv_match(blocking=False)
            if msg is None:
                return
            if msg.get_type() == "STATUSTEXT":
                print("  pixhawk:", msg.text, flush=True)

    def check_alt_hold(self):

        self.poll()

        if self.link.flightmode != "ALT_HOLD":
            raise RuntimeError(
                "Pixhawk harus berada di mode ALT_HOLD"
            )

    # ========================================================
    # DEPTH TARGET
    # ========================================================

    def set_depth_target(self, depth_m):

        if not math.isfinite(depth_m) or depth_m < 0:
            raise ValueError(
                "depth_m harus berupa angka >= 0"
            )

        self.check_alt_hold()

        # Kedalaman positif diubah menjadi altitude negatif.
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

    # ========================================================
    # HEADING TARGET
    # ========================================================

    def get_heading(self, timeout=2):

        msg = self.link.recv_match(
            type="ATTITUDE",
            blocking=True,
            timeout=timeout
        )

        if msg is None:
            raise RuntimeError(
                "Data ATTITUDE tidak diterima"
            )

        return math.degrees(msg.yaw) % 360.0

    def send_heading_target(self, heading_deg):

        if (
            not math.isfinite(heading_deg)
            or not 0 <= heading_deg < 360
        ):
            raise ValueError(
                "Heading harus berada pada rentang 0 sampai 359.99 derajat"
            )

        self.check_alt_hold()

        yaw = math.radians(heading_deg)

        quaternion = [
            math.cos(yaw / 2),
            0.0,
            0.0,
            math.sin(yaw / 2)
        ]

        # Mengabaikan body roll, pitch, dan yaw rate.
        # Attitude quaternion tetap digunakan.
        type_mask = 0x47

        self.link.mav.heartbeat_send(
            self.M.MAV_TYPE_GCS,
            self.M.MAV_AUTOPILOT_INVALID,
            0, 0, 0
        )

        self.link.mav.set_attitude_target_send(
            int(time.monotonic() * 1000) & 0xFFFFFFFF,
            self.link.target_system,
            self.link.target_component,
            type_mask,
            quaternion,
            0.0, 0.0, 0.0,
            0.5
        )

    # ========================================================
    # AUTO CONTROL
    # ========================================================

    @staticmethod
    def convert_control(value):

        if not math.isfinite(value):
            raise ValueError("Nilai kontrol harus berupa angka")

        if not -1.0 <= value <= 1.0:
            raise ValueError(
                "Surge dan sway harus berada pada rentang -1.0 sampai 1.0"
            )

        return int(round(value * MAX_CONTROL))

    def send_auto(
        self,
        surge=0.0,
        sway=0.0,
        heading_target=0.0,
        depth_target=0.0
    ):
        """
        Mengirim satu siklus perintah otomatis.

        surge          : maju/mundur (-1.0 sampai 1.0)
        sway           : kiri/kanan (-1.0 sampai 1.0)
        heading_target : target heading (derajat)
        depth_target   : target kedalaman (meter)
        """

        self.check_alt_hold()

        x = self.convert_control(surge)
        y = self.convert_control(sway)

        # Kirim target kedalaman.
        self.set_depth_target(depth_target)

        # Kirim target heading.
        self.send_heading_target(heading_target)

        # Kirim perintah surge dan sway.
        # Z = 500 berarti tidak memberi perintah naik/turun.
        # R = 0 berarti tidak memberi perintah yaw manual.
        self.link.mav.heartbeat_send(
            self.M.MAV_TYPE_GCS,
            self.M.MAV_AUTOPILOT_INVALID,
            0, 0, 0
        )

        self.link.mav.manual_control_send(
            self.link.target_system,
            x,
            y,
            500,
            0,
            0
        )

    def hold_auto(
        self,
        surge=0.0,
        sway=0.0,
        heading_target=0.0,
        depth_target=0.0,
        seconds=10.0,
        period=CONTROL_PERIOD
    ):
        """
        Mempertahankan perintah otomatis selama seconds.
        """

        if seconds <= 0:
            raise ValueError("seconds harus lebih dari 0")

        if period <= 0:
            raise ValueError("period harus lebih dari 0")

        end = time.monotonic() + seconds

        while time.monotonic() < end:

            self.send_auto(
                surge=surge,
                sway=sway,
                heading_target=heading_target,
                depth_target=depth_target
            )

            time.sleep(period)

        self.send_neutral()

    # ========================================================
    # MANUAL CONTROL / NEUTRAL
    # ========================================================

    def send_neutral(self):

        self.send(NEUTRAL, period=0)
        self.poll()

    def send(self, xyzr, on_servo=None, period=CONTROL_PERIOD):
        """Kirim satu MANUAL_CONTROL lalu baca pesan selama period detik."""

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
                type=["STATUSTEXT", "SERVO_OUTPUT_RAW"],
                blocking=True,
                timeout=0.05
            )

            if msg and msg.get_type() == "STATUSTEXT":
                print("  pixhawk:", msg.text, flush=True)

            elif msg and on_servo:
                on_servo([getattr(msg, f"servo{i}_raw") for i in range(1, 8)])

    def hold(self, xyzr, seconds, on_servo=None):

        end = time.monotonic() + seconds

        while time.monotonic() < end:
            self.send(xyzr, on_servo)

    # ========================================================
    # ARM / DISARM
    # ========================================================

    def arm(self):

        self.hold(NEUTRAL, 1.0)

        if not self._arm(1):
            self.armed = False
            raise RuntimeError("ARM DITOLAK oleh Pixhawk")

        self.armed = True

        self.hold(NEUTRAL, 1.5)


    def disarm(self):

        if not self.armed:
            return True

        self.send_neutral()
        time.sleep(0.5)

        for attempt in range(1, 3):

            print(
                f"[DISARM] Percobaan {attempt}/2",
                flush=True
            )

            ack_ok = self._arm(0)

            # Verifikasi kondisi aktual dari HEARTBEAT Pixhawk
            deadline = time.monotonic() + 2.0
            armed_state = None

            while time.monotonic() < deadline:

                msg = self.link.recv_match(
                    type="HEARTBEAT",
                    blocking=True,
                    timeout=0.3
                )

                if msg is None:
                    continue

                if msg.get_srcSystem() != self.link.target_system:
                    continue

                armed_state = bool(
                    msg.base_mode &
                    self.M.MAV_MODE_FLAG_SAFETY_ARMED
                )

                if not armed_state:
                    break

            if armed_state is False:
                self.armed = False
                print(
                    "[DISARM] BERHASIL - HEARTBEAT mengonfirmasi DISARM",
                    flush=True
                )
                return True

            if armed_state is None:
                print(
                    "[DISARM] HEARTBEAT belum diterima",
                    flush=True
                )
            else:
                print(
                    "[DISARM] Pixhawk masih ARM",
                    flush=True
                )

            if attempt == 1:
                self.send_neutral()
                time.sleep(0.5)

        print(
            "[WARNING] DISARM belum terkonfirmasi. "
            "Gunakan kill fisik jika diperlukan.",
            flush=True
        )

        return False

    def _arm(self, value):

        M = self.M

        print(
            f"[ARM DEBUG] target_system={self.link.target_system}, "
            f"target_component={self.link.target_component}, "
            f"value={value}",
            flush=True
        )

        self.link.mav.command_long_send(
            self.link.target_system,
            1,
            M.MAV_CMD_COMPONENT_ARM_DISARM,
            0,
            value,
            0, 0, 0, 0, 0, 0
        )

        action = "ARM" if value == 1 else "DISARM"
        print(f"Menunggu respons {action} dari Pixhawk...", flush=True)

        deadline = time.monotonic() + 5.0
        ack_result = None

        while time.monotonic() < deadline:

            # Pertahankan heartbeat GCS
            self.link.mav.heartbeat_send(
                M.MAV_TYPE_GCS,
                M.MAV_AUTOPILOT_INVALID,
                0, 0, 0
            )

            # Pertahankan manual control netral
            self.link.mav.manual_control_send(
                self.link.target_system,
                *NEUTRAL,
                0
            )

            msg = self.link.recv_match(
                type=["COMMAND_ACK", "STATUSTEXT"],
                blocking=True,
                timeout=0.1
            )

            if msg is None:
                continue

            if msg.get_type() == "STATUSTEXT":
                print(
                    f"[PIXHAWK STATUSTEXT] "
                    f"id={getattr(msg, 'id', 0)} "
                    f"severity={msg.severity} "
                    f"text={msg.text}",
                    flush=True
                )
            elif (
                msg.get_type() == "COMMAND_ACK"
                and msg.command == M.MAV_CMD_COMPONENT_ARM_DISARM
            ):
                ack_result = msg.result

                print(
                    f"{action} ACK: result={ack_result}",
                    flush=True
                )

                break

        if ack_result is None:
            print(f"{action} ACK: TIMEOUT", flush=True)
            print(f"[{action}] Memeriksa status melalui HEARTBEAT...", flush=True)

            deadline = time.monotonic() + 3.0

            while time.monotonic() < deadline:
                self.link.mav.heartbeat_send(
                    M.MAV_TYPE_GCS,
                    M.MAV_AUTOPILOT_INVALID,
                    0, 0, 0
                )

                msg = self.link.recv_match(
                    type="HEARTBEAT",
                    blocking=True,
                    timeout=0.3
                )

                if msg is None:
                    continue

                if msg.get_srcSystem() != self.link.target_system:
                    continue

                armed_state = bool(
                    msg.base_mode & M.MAV_MODE_FLAG_SAFETY_ARMED
                )

                if value == 1 and armed_state:
                    self.armed = True
                    print("[ARM] HEARTBEAT mengonfirmasi ARMED", flush=True)
                    return True

                if value == 0 and not armed_state:
                    self.armed = False
                    print("[DISARM] HEARTBEAT mengonfirmasi DISARM", flush=True)
                    return True

            print(f"[{action}] Status belum terkonfirmasi", flush=True)
            return False

        return ack_result == M.MAV_RESULT_ACCEPTED

    def set_mode(self, mode_name, timeout=5):
        modes = self.link.mode_mapping()

        if modes is None or mode_name not in modes:
            raise RuntimeError(f"Mode {mode_name} tidak tersedia")

        mode_id = modes[mode_name]

        self.link.set_mode(mode_id)

        deadline = time.monotonic() + timeout

        while time.monotonic() < deadline:
            msg = self.link.recv_match(
                type="HEARTBEAT",
                blocking=True,
                timeout=0.5
            )

            if msg is None:
                continue

            current_mode = self.mavutil.mode_string_v10(msg)

            if current_mode == mode_name:
                print(f"[MODE] {mode_name} aktif")
                return True

        print(f"[ERROR] Gagal mengubah mode ke {mode_name}")
        return False

    # ========================================================
    # CLOSE
    # ========================================================

    def close(self):

        if getattr(self.link, "tlog", None):
            self.link.tlog.close()

        self.link.close()
