"""MAVLink ke Pixhawk (ArduSub) dengan jalur yang sama seperti joystick QGroundControl.

Di ALT_HOLD, QGC stabil karena hanya mengirim MANUAL_CONTROL; ArduSub sendiri menahan depth, roll/pitch,
dan heading. Modul ini meniru itu:
- Satu thread I/O memegang socket: membaca semua pesan dan mengirim setpoint terakhir sebagai
  MANUAL_CONTROL pada laju tetap (SEND_HZ), plus HEARTBEAT GCS 1 Hz. Pemanggil tidak pernah menulis
  ke socket; perintah lain (ARM, mode) dititipkan ke thread itu. Satu penulis = tlog rapi, tanpa balapan.
- Tidak mengirim SET_ATTITUDE_TARGET / SET_POSITION_TARGET_GLOBAL_INT. Di ArduSub 4.1 keduanya
  mengganti jalur kontrol ALT_HOLD (target roll/pitch/yaw dari pesan; lompatan target z tanpa batas laju).
  Target depth/heading dicapai lewat stick z/r (loop luar di thread I/O), lalu ditahan ALT_HOLD.
- Satu proses pengirim: kunci file. Proses PixhawkLink kedua langsung gagal (dua pengirim sysid 255
  sama-sama diterima ArduSub dan perintahnya saling menimpa).
- Setpoint basi (pemanggil macet > STALE_S) -> netral, ALT_HOLD menahan.
"""

import fcntl
import math
import pathlib
import struct
import sys
import threading
import time

from collections import defaultdict, deque


# ============================================================
# KONFIGURASI
# ============================================================

MAX_CONTROL = 500
MAX_STICK = 300
NEUTRAL = (0, 0, 500, 0)

DEFAULT_DEVICE = "udpin:127.0.0.1:14551"

CONTROL_PERIOD = 0.1     # periode tunggu send()/hold() pemanggil
SEND_HZ = 20             # laju MANUAL_CONTROL ke Pixhawk, tidak bergantung pemanggil
STALE_S = 0.5            # setpoint lebih tua dari ini -> netral
HEARTBEAT_TIMEOUT = 2.0
ARMED_FLAG = 128         # MAV_MODE_FLAG_SAFETY_ARMED

SOURCE_SYSTEM = 255      # = SYSID_MYGCS (ArduSub hanya menerima MANUAL_CONTROL dari sysid ini)
SOURCE_COMPONENT = 191   # onboard computer; QGC = 190, jadi log bisa membedakan pengirim
LOCK_PATH = "/tmp/pixhawk_link.lock"

# Loop luar depth/heading lewat stick. Knob kalibrasi: ubah per instance (link.depth_kp = ...)
# setelah uji kolam. ArduSub punya deadzone throttle di sekitar 500, jadi di luar deadband
# perintah minimal DEPTH_Z_MIN agar benar-benar naik/turun.
DEPTH_DEADBAND = 0.05    # m
DEPTH_KP = 400.0         # satuan stick per meter galat
DEPTH_Z_MIN = 200       # 120 tak cukup: kolam 29 Des z=700 (naik) 30 s tak bergerak (JS_GAIN 0,5 + deadzone)
DEPTH_Z_MAX = 300
DEPTH_SLEW = 600.0       # satuan stick per detik
HEADING_DEADBAND = 3.0   # derajat
HEADING_KP = 6.0         # satuan stick per derajat
HEADING_R_MAX = 200
SENSOR_STALE_S = 1.0     # depth/yaw lebih tua dari ini -> loop luar diam (stick netral)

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


def wrap(d):
    return (d + 180) % 360 - 180


def depth_stick(error_m, deadband=DEPTH_DEADBAND, kp=DEPTH_KP, z_min=DEPTH_Z_MIN, z_max=DEPTH_Z_MAX):
    """error_m = target - depth (positif = terlalu dangkal -> turun -> z < 500). Hasil z 0..1000."""
    if abs(error_m) <= deadband:
        return 500
    push = min(z_max, z_min + kp * (abs(error_m) - deadband))
    return int(round(500 - math.copysign(push, error_m)))


def heading_stick(error_deg, deadband=HEADING_DEADBAND, kp=HEADING_KP, r_max=HEADING_R_MAX):
    """error_deg = wrap(target - yaw) (positif = putar kanan/searah jarum jam -> r > 0)."""
    if abs(error_deg) <= deadband:
        return 0
    return int(round(max(-r_max, min(r_max, kp * error_deg))))


def slew(previous, wanted, max_step):
    return previous + max(-max_step, min(max_step, wanted - previous))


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
    # Lock: skrip lama kadang masih menulis langsung lewat link.link.mav dari thread utama.
    link.tlog = log.open("wb")
    lock = threading.Lock()

    def write(msg):
        with lock:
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

    def __init__(self, device=DEFAULT_DEVICE, required_mode=None, log=True, manual_control=True):
        """required_mode=None: pindahkan ke ALT_HOLD. Selain itu mode harus sudah sesuai.
        manual_control=False: thread I/O hanya mengirim HEARTBEAT GCS (eksperimen ALT_HOLD tanpa stick)."""
        self.manual_control = manual_control

        self._lock_file = open(LOCK_PATH, "w")
        try:
            fcntl.flock(self._lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self._lock_file.close()
            raise RuntimeError(
                "PixhawkLink lain sedang berjalan di Jetson ini (dua pengirim MANUAL_CONTROL "
                "saling menimpa). Hentikan dulu: ps aux | grep python; systemctl status auv-video"
            )

        try:
            self._open(device, required_mode, log)
        except BaseException:
            self.close()
            raise

    def _open(self, device, required_mode, log):

        from pymavlink import mavutil

        self.mavutil = mavutil
        self.M = mavutil.mavlink

        self.armed = False
        self.mode = None
        self.heartbeat = None
        self.last_heartbeat_time = 0.0

        self.depth_kp, self.depth_deadband = DEPTH_KP, DEPTH_DEADBAND
        self.depth_z_min, self.depth_z_max, self.depth_slew = DEPTH_Z_MIN, DEPTH_Z_MAX, DEPTH_SLEW
        self.heading_kp, self.heading_deadband, self.heading_r_max = HEADING_KP, HEADING_DEADBAND, HEADING_R_MAX

        serial = {"baud": 115200} if device.startswith("/dev/serial/") else {}
        self.link = mavutil.mavlink_connection(
            device,
            autoreconnect=False,
            source_system=SOURCE_SYSTEM,
            source_component=SOURCE_COMPONENT,
            **serial
        )

        if log:
            self.log_path = start_log(self.link, log)

        hb = self.link.wait_heartbeat(timeout=10)

        if hb is None:
            raise RuntimeError("No heartbeat from Pixhawk")

        if hb.get_type() == "BAD_DATA":
            raise RuntimeError("Data HEARTBEAT Pixhawk tidak valid")

        if hb.get_srcSystem() != self.link.target_system:
            raise RuntimeError("HEARTBEAT bukan berasal dari target Pixhawk")

        mode = mavutil.mode_string_v10(hb)

        if required_mode is not None and mode != required_mode:
            raise RuntimeError(
                f"Mode Pixhawk {mode}, harus {required_mode}"
            )

        self.heartbeat = hb
        self.mode = mode
        self.last_heartbeat_time = time.monotonic()
        self.armed = bool(hb.base_mode & ARMED_FLAG)

        # Status bersama thread I/O dan pemanggil, dijaga _rx_condition.
        self._rx_condition = threading.Condition()
        self._rx_messages = defaultdict(lambda: deque(maxlen=200))
        self._outbox = deque()
        self._setpoint = NEUTRAL
        self._setpoint_time = 0.0
        self._depth_target = None
        self._heading_target = None
        self._depth = (None, 0.0)      # (m, waktu monotonic)
        self.depth_zero = 0.0          # offset permukaan (zero_depth); baro Pixhawk bisa geser ~0,6 m (kolam 29 Des)
        self._yaw = (None, 0.0)        # (derajat 0..360, waktu)
        self._z_sent = 500.0
        self.last_sent = NEUTRAL

        self._rx_stop = threading.Event()
        self._rx_thread = threading.Thread(
            target=self._io_loop,
            name="Pixhawk-MAVLink-IO",
            daemon=True
        )
        self._rx_thread.start()

        print(
            f"[MAVLINK] I/O aktif {SEND_HZ} Hz | "
            f"MODE={self.mode} | ARMED={self.armed}",
            flush=True
        )

        # set_mode() menunggu HEARTBEAT dari antrean, jadi baru setelah thread jalan.
        if required_mode is None and mode != "ALT_HOLD" and not self.set_mode("ALT_HOLD"):
            raise RuntimeError("Gagal mengubah mode Pixhawk ke ALT_HOLD")

    # ========================================================
    # THREAD I/O: satu-satunya pembaca dan penulis socket
    # ========================================================

    def _io_loop(self):

        period = 1.0 / SEND_HZ
        next_send = time.monotonic()
        next_heartbeat = next_send

        while not self._rx_stop.is_set():

            try:
                msg = self.link.recv_match(
                    blocking=True,
                    timeout=max(0.0, min(period, next_send - time.monotonic()))
                )
                if msg is not None and msg.get_type() != "BAD_DATA":
                    self._store(msg)

                while self._outbox:
                    self._outbox.popleft()()

                now = time.monotonic()
                if now >= next_send:
                    if now >= next_heartbeat:
                        self.link.mav.heartbeat_send(
                            self.M.MAV_TYPE_GCS,
                            self.M.MAV_AUTOPILOT_INVALID,
                            0, 0, 0
                        )
                        next_heartbeat = now + 1.0
                    if self.manual_control:
                        xyzr = self._command(now, period)
                        self.link.mav.manual_control_send(self.link.target_system, *xyzr, 0)
                        self.last_sent = xyzr
                    next_send = max(next_send + period, now)

            except Exception as exc:

                if not self._rx_stop.is_set():
                    print(f"[MAVLINK IO ERROR] {exc}", flush=True)
                    time.sleep(0.1)

    def _store(self, msg):

        msg_type = msg.get_type()
        now = time.monotonic()

        with self._rx_condition:

            if msg_type == "HEARTBEAT" and msg.get_srcSystem() == self.link.target_system:
                self.heartbeat = msg
                self.last_heartbeat_time = now
                self.armed = bool(msg.base_mode & ARMED_FLAG)
                self.mode = self.mavutil.mode_string_v10(msg)

            elif msg_type == "GLOBAL_POSITION_INT":
                # Depth EKF (Bar30) yang dipakai ALT_HOLD. VFR_HUD.alt di Pixhawk ini selalu 0 (log kolam 19 Des).
                self._depth = (-msg.relative_alt / 1000.0 - self.depth_zero, now)

            elif msg_type == "ATTITUDE":
                self._yaw = (math.degrees(msg.yaw) % 360.0, now)

            self._rx_messages[msg_type].append(msg)
            self._rx_condition.notify_all()

    def _command(self, now, period):
        """Setpoint pemanggil + loop luar depth/heading. Dipanggil hanya dari thread I/O."""

        with self._rx_condition:
            if now - self._setpoint_time > STALE_S:
                x, y, z, r = NEUTRAL
                depth_target = heading_target = None
            else:
                x, y, z, r = self._setpoint
                depth_target, heading_target = self._depth_target, self._heading_target
            depth, depth_time = self._depth
            yaw, yaw_time = self._yaw

        if depth_target is not None:
            z = 500
            if depth is not None and now - depth_time < SENSOR_STALE_S:
                z = depth_stick(depth_target - depth, self.depth_deadband, self.depth_kp,
                                self.depth_z_min, self.depth_z_max)

        if heading_target is not None:
            turn = 0
            if yaw is not None and now - yaw_time < SENSOR_STALE_S:
                turn = heading_stick(wrap(heading_target - yaw), self.heading_deadband,
                                     self.heading_kp, self.heading_r_max)
            # Kanal yaw mengikuti kalibrasi mixer (Y_FROM/R_FROM), sama seperti stick(); dulu selalu r = geser samping.
            if Y_FROM[0] == 'yaw':
                y = Y_FROM[1] * turn
            else:
                r = R_FROM[1] * turn

        # Perubahan z dibatasi lajunya (tanpa lompatan stick ke ALT_HOLD); netral tetap langsung.
        self._z_sent = 500.0 if z == 500 else slew(self._z_sent, z, self.depth_slew * period)
        return (int(x), int(y), int(round(self._z_sent)), int(r))

    def _post(self, action):
        """Titipkan satu penulisan socket ke thread I/O."""
        self._outbox.append(action)

    # ========================================================
    # AMBIL PESAN / STATUS
    # ========================================================

    def wait_message(self, msg_type, timeout=2.0, predicate=None):
        """Ambil pesan dari antrean thread I/O (tidak membaca socket)."""

        types = [msg_type] if isinstance(msg_type, str) else msg_type
        deadline = time.monotonic() + timeout

        with self._rx_condition:
            while True:
                for current_type in types:
                    messages = self._rx_messages[current_type]
                    for index, msg in enumerate(messages):
                        if predicate is None or predicate(msg):
                            del messages[index]
                            return msg

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._rx_condition.wait(remaining)

    def heartbeat_status(self):

        with self._rx_condition:
            age = time.monotonic() - self.last_heartbeat_time
            return {
                "received": age < HEARTBEAT_TIMEOUT,
                "age": age,
                "armed": self.armed,
                "mode": self.mode
            }

    def check_alt_hold(self):

        with self._rx_condition:
            current_mode = self.mode

        if current_mode != "ALT_HOLD":
            raise RuntimeError(
                f"Pixhawk harus ALT_HOLD, sekarang {current_mode}"
            )

    def zero_depth(self):
        """Anggap posisi sekarang = permukaan (0 m). Panggil saat kapal mengapung; param Pixhawk tidak diubah."""
        raw = self.depth()
        if raw is not None:
            with self._rx_condition:
                self.depth_zero += raw
                self._depth = (None, 0.0)  # nilai lama belum dikurangi offset: tunggu pesan berikut
        return raw

    def depth(self):
        """Kedalaman terakhir (m, positif ke bawah) dari GLOBAL_POSITION_INT, atau None."""
        with self._rx_condition:
            value, stamp = self._depth
        return value if value is not None and time.monotonic() - stamp < SENSOR_STALE_S else None

    def get_heading(self, timeout=2):

        end = time.monotonic() + timeout
        while time.monotonic() < end:
            with self._rx_condition:
                value, stamp = self._yaw
            if value is not None and time.monotonic() - stamp < 0.5:
                return value
            time.sleep(0.02)

        raise RuntimeError("Data ATTITUDE tidak diterima")

    # ========================================================
    # SETPOINT (pemanggil tidak menulis ke socket)
    # ========================================================

    def _set(self, xyzr=None, depth_target=..., heading_target=...):

        with self._rx_condition:
            if xyzr is not None:
                self._setpoint = tuple(xyzr)
            if depth_target is not ...:
                self._depth_target = depth_target
            if heading_target is not ...:
                self._heading_target = heading_target
            self._setpoint_time = time.monotonic()


    def set_manual_control(self, x, y, z, r):
        """Memperbarui setpoint manual. Pengiriman dilakukan oleh I/O thread."""

        x = int(max(-1000, min(1000, x)))
        y = int(max(-1000, min(1000, y)))
        z = int(max(0, min(1000, z)))
        r = int(max(-1000, min(1000, r)))

        self._set((x, y, z, r), None, None)

    def set_depth_target(self, depth_m):
        """Target depth lewat stick z (loop luar); di dalam deadband stick netral dan ALT_HOLD menahan."""

        if not math.isfinite(depth_m) or depth_m < 0:
            raise ValueError("depth_m harus berupa angka >= 0")

        self.check_alt_hold()
        self._set(depth_target=float(depth_m))

    def send_heading_target(self, heading_deg):
        """Target heading lewat stick r (loop luar); di dalam deadband r = 0 dan ArduSub menahan heading."""

        if not math.isfinite(heading_deg) or not 0 <= heading_deg < 360:
            raise ValueError("Heading harus berada pada rentang 0 sampai 359.99 derajat")

        self.check_alt_hold()
        self._set(heading_target=float(heading_deg))

    def steer(self, xyzr, heading_deg):
        """Stick xyzr (mis. maju) + tahan heading_deg (None = yaw dari xyzr). Target depth tidak dihapus."""

        self.check_alt_hold()
        self._set(tuple(xyzr), heading_target=None if heading_deg is None else float(heading_deg) % 360)

    def clear_targets(self):
        self._set(depth_target=None, heading_target=None)

    @staticmethod
    def convert_control(value):

        if not math.isfinite(value):
            raise ValueError("Nilai kontrol harus berupa angka")

        if not -1.0 <= value <= 1.0:
            raise ValueError("Surge dan sway harus berada pada rentang -1.0 sampai 1.0")

        return int(round(value * MAX_CONTROL))

    def send_auto(self, surge=0.0, sway=0.0, heading_target=0.0, depth_target=0.0):
        """Satu siklus otomatis: surge/sway lewat stick, depth dan heading lewat loop luar."""

        self.check_alt_hold()

        if not math.isfinite(depth_target) or depth_target < 0:
            raise ValueError("depth_m harus berupa angka >= 0")

        if not math.isfinite(heading_target) or not 0 <= heading_target < 360:
            raise ValueError("Heading harus berada pada rentang 0 sampai 359.99 derajat")

        x, y = self.convert_control(surge), self.convert_control(sway)
        self._set((x, y, 500, 0), float(depth_target), float(heading_target))

    def hold_auto(self, surge=0.0, sway=0.0, heading_target=0.0, depth_target=0.0,
                  seconds=10.0, period=CONTROL_PERIOD):

        if seconds <= 0:
            raise ValueError("seconds harus lebih dari 0")

        if period <= 0:
            raise ValueError("period harus lebih dari 0")

        end = time.monotonic() + seconds

        while time.monotonic() < end:
            self.send_auto(surge=surge, sway=sway, heading_target=heading_target, depth_target=depth_target)
            time.sleep(period)

        self.send_neutral()

    def poll(self):
        """Cetak STATUSTEXT yang sudah diterima (tidak membaca socket)."""
        while True:
            msg = self.wait_message("STATUSTEXT", timeout=0)
            if msg is None:
                return
            print("  pixhawk:", msg.text, flush=True)

    def send_neutral(self):

        self.send(NEUTRAL, period=0)

    def send(self, xyzr, on_servo=None, period=CONTROL_PERIOD):
        """Stick manual langsung (mematikan target depth/heading), lalu proses pesan selama period detik."""

        self._set(xyzr, None, None)
        stop = time.monotonic() + period

        while True:
            msg = self.wait_message(
                ["STATUSTEXT", "SERVO_OUTPUT_RAW"],
                timeout=max(0.0, stop - time.monotonic())
            )

            if msg and msg.get_type() == "STATUSTEXT":
                print("  pixhawk:", msg.text, flush=True)

            elif msg and on_servo:
                on_servo([getattr(msg, f"servo{i}_raw") for i in range(1, 8)])

            if time.monotonic() >= stop:
                return

    def hold(self, xyzr, seconds, on_servo=None, period=CONTROL_PERIOD):

        end = time.monotonic() + seconds

        while time.monotonic() < end:
            self.send(xyzr, on_servo, period)

    # ========================================================
    # ARM / DISARM
    # ========================================================

    def arm(self):

        print("[ARM] Mengirim input netral...", flush=True)
        self.hold(NEUTRAL, 1.0)

        print("[ARM] Mengirim perintah ARM...", flush=True)

        if not self._arm(1):
            self.armed = False
            raise RuntimeError("ARM DITOLAK oleh Pixhawk")

        print("[ARM] ACK diterima. Memverifikasi HEARTBEAT...", flush=True)

        if not self._wait_armed(True, 3.0):
            self.armed = False
            raise RuntimeError(
                "ARM ACK diterima tetapi HEARTBEAT belum mengonfirmasi ARMED"
            )

        self.armed = True

        print("[ARM] HEARTBEAT mengonfirmasi ARMED", flush=True)

        self.hold(NEUTRAL, 1.5)

    def disarm(self):

        if not self.armed:
            return True

        self.hold(NEUTRAL, 0.5)

        for attempt in range(1, 3):

            print(f"[DISARM] Percobaan {attempt}/2", flush=True)

            self._arm(0)
            if self._wait_armed(False, 2.0):
                print("[DISARM] BERHASIL - HEARTBEAT mengonfirmasi DISARM", flush=True)
                return True

            print("[DISARM] Pixhawk masih ARM / HEARTBEAT belum diterima", flush=True)
            if attempt == 1:
                self.hold(NEUTRAL, 0.5)

        print("[WARNING] DISARM belum terkonfirmasi. Gunakan kill fisik jika diperlukan.", flush=True)
        return False

    def _wait_armed(self, wanted, timeout):
        """True bila HEARTBEAT Pixhawk menunjukkan status armed == wanted dalam timeout."""

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            msg = self.wait_message(
                "HEARTBEAT",
                timeout=0.3,
                predicate=lambda m: m.get_srcSystem() == self.link.target_system
            )
            if msg is not None and bool(msg.base_mode & ARMED_FLAG) == wanted:
                self.armed = wanted
                return True
        return False

    def _arm(self, value):

        M = self.M
        action = "ARM" if value == 1 else "DISARM"

        self._post(lambda: self.link.mav.command_long_send(
            self.link.target_system,
            1,
            M.MAV_CMD_COMPONENT_ARM_DISARM,
            0,
            value,
            0, 0, 0, 0, 0, 0
        ))

        print(f"Menunggu respons {action} dari Pixhawk...", flush=True)

        deadline = time.monotonic() + 5.0
        ack_result = None

        while time.monotonic() < deadline:

            msg = self.wait_message(["COMMAND_ACK", "STATUSTEXT"], timeout=0.1)

            if msg is None:
                continue

            if msg.get_type() == "STATUSTEXT":
                print(f"[PIXHAWK STATUSTEXT] severity={msg.severity} text={msg.text}", flush=True)

            elif msg.command == M.MAV_CMD_COMPONENT_ARM_DISARM:
                ack_result = msg.result
                print(f"{action} ACK: result={ack_result}", flush=True)
                break

        if ack_result is None:
            print(f"{action} ACK: TIMEOUT, memeriksa status melalui HEARTBEAT...", flush=True)
            if self._wait_armed(value == 1, 3.0):
                print(f"[{action}] HEARTBEAT mengonfirmasi", flush=True)
                return True
            print(f"[{action}] Status belum terkonfirmasi", flush=True)
            return False

        return ack_result == M.MAV_RESULT_ACCEPTED

    # ========================================================
    # MODE
    # ========================================================

    def set_mode(self, mode_name, timeout=5):

        modes = self.link.mode_mapping()

        if modes is None or mode_name not in modes:
            raise RuntimeError(f"Mode {mode_name} tidak tersedia")

        mode_id = modes[mode_name]
        self._post(lambda: self.link.set_mode(mode_id))

        deadline = time.monotonic() + timeout

        while time.monotonic() < deadline:

            msg = self.wait_message(
                "HEARTBEAT",
                timeout=0.5,
                predicate=lambda m: m.get_srcSystem() == self.link.target_system
            )

            if msg is not None and self.mavutil.mode_string_v10(msg) == mode_name:
                print(f"[MODE] {mode_name} aktif", flush=True)
                return True

        print(f"[ERROR] Gagal mengubah mode ke {mode_name}", flush=True)
        return False

    # ========================================================
    # CLOSE
    # ========================================================

    def close(self):
        """Netral beberapa siklus, hentikan thread, tutup log dan koneksi, lepas kunci. Aman dipanggil kapan saja."""

        if getattr(self, "_closed", False):
            return
        self._closed = True

        if hasattr(self, "_rx_thread"):
            self._set(NEUTRAL, None, None)
            time.sleep(3.0 / SEND_HZ)
            self._rx_stop.set()
            self._rx_thread.join(timeout=1.0)
            print("[MAVLINK] I/O berhenti", flush=True)

        link = getattr(self, "link", None)
        if link is not None:
            if getattr(link, "tlog", None):
                link.tlog.close()
            link.close()

        if getattr(self, "_lock_file", None) and not self._lock_file.closed:
            fcntl.flock(self._lock_file, fcntl.LOCK_UN)
            self._lock_file.close()
