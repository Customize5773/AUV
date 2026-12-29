"""Uji thruster di meja (checklist langkah 7): satu kanal sekali, kecepatan (--delta) dan durasi (--seconds) diatur.

Default SIMULASI: hanya mencetak perintah, tidak membuka port. Kirim sungguhan hanya dengan --send
DAN mengetik 'jalankan' di terminal. Memakai MAV_CMD_DO_MOTOR_TEST ArduSub: Pixhawk sendiri
mematikan motor setelah timeout; --arm meng-arm per motor lalu disarm. Tidak mengubah parameter atau mode.
Wajib: baling-baling dilepas, satu orang memegang kill fisik.
"""
import argparse
import pathlib
import time

N, NEUTRAL, MAX_DELTA, MAX_SECONDS = 7, 1500, 400, 10.0  # batas keras = MOT_PWM_MIN/MAX Pixhawk (1100..1900 us)
CAREFUL_DELTA = 50  # di atas ini alat minta konfirmasi tambahan


def plan(channels, delta, seconds):
    """Daftar (motor 1-based, pwm, detik). Menolak nilai di luar batas, bukan memotongnya."""
    if not delta or abs(delta) > MAX_DELTA: raise ValueError(f'delta harus -{MAX_DELTA}..{MAX_DELTA} us, bukan 0 (negatif = arah balik)')
    if not 0 < seconds <= MAX_SECONDS: raise ValueError(f'durasi harus 0..{MAX_SECONDS} s')
    if not channels or any(not 1 <= c <= N for c in channels): raise ValueError(f'kanal harus 1..{N}')
    return [(c, NEUTRAL + delta, seconds) for c in channels]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('device')
    ap.add_argument('--channels', type=int, nargs='+', default=list(range(1, N + 1)))
    ap.add_argument('--delta', type=int, default=30, help='kecepatan: us dari 1500, -400..400 (negatif = mundur), default 30')
    ap.add_argument('--seconds', type=float, default=1.5, help='lama nyala per motor, maks 10 s')
    ap.add_argument('--send', action='store_true', help='kirim sungguhan (default simulasi)')
    ap.add_argument('--arm', action='store_true', help='arm dulu (ArduSub mewajibkan), selalu disarm di akhir')
    args = ap.parse_args()
    try:
        steps = plan(args.channels, args.delta, args.seconds)
    except ValueError as e:
        ap.error(str(e))
    for c, pwm, s in steps:
        print(f'motor {c}: MAV_CMD_DO_MOTOR_TEST pwm={pwm} us selama {s} s')
    if not args.send:
        print('SIMULASI: tidak ada yang dikirim.')
        return
    udp = args.device.startswith('udpin:127.0.0.1:')  # lewat MAVProxy (serial Pixhawk dipegang MAVProxy)
    if not udp and not (args.device.startswith('/dev/serial/by-id/') and pathlib.Path(args.device).is_char_device()):
        ap.error('device: /dev/serial/by-id/... atau udpin:127.0.0.1:PORT (MAVProxy)')
    if input("Baling-baling dilepas & kill dipegang? ketik 'jalankan': ").strip() != 'jalankan':
        ap.exit(1, 'dibatalkan\n')
    if abs(args.delta) > CAREFUL_DELTA and input(f"PWM {NEUTRAL + args.delta} us cukup kuat. Kapal diikat/aman? ketik 'ya': ").strip() != 'ya':
        ap.exit(1, 'dibatalkan\n')
    from pymavlink import mavutil
    link = mavutil.mavlink_connection(args.device, baud=115200, autoreconnect=False)
    try:
        if link.wait_heartbeat(timeout=5) is None:
            ap.exit(1, 'no heartbeat\n')
        M = mavutil.mavlink

        def wait(command, seconds, peak=None):
            """Kirim heartbeat GCS 2 Hz, cetak STATUSTEXT, kembalikan hasil ACK untuk command."""
            end, ack, beat = time.monotonic() + seconds, None, 0
            while time.monotonic() < end:
                if time.monotonic() > beat:
                    link.mav.heartbeat_send(M.MAV_TYPE_GCS, M.MAV_AUTOPILOT_INVALID, 0, 0, 0); beat = time.monotonic() + .5
                o = link.recv_match(type=['COMMAND_ACK', 'STATUSTEXT', 'SERVO_OUTPUT_RAW'], blocking=True, timeout=.2)
                if not o: continue
                t = o.get_type()
                if t == 'COMMAND_ACK' and o.command == command: ack = o.result
                elif t == 'STATUSTEXT': print('  pixhawk:', o.text)
                elif t == 'SERVO_OUTPUT_RAW' and peak is not None:
                    for i in range(1, 17):
                        v = getattr(o, f'servo{i}_raw', 0)
                        if v and v != NEUTRAL: peak[i] = v
            return ack

        def send(command, *p):
            link.mav.command_long_send(link.target_system, link.target_component, command, 0, *(p + (0,) * (7 - len(p))))

        def show(name, ack): print(f'{name}:', 'ACCEPTED' if ack == 0 else f'result={"no ack" if ack is None else ack} (4=FAILED, 1=TEMP_REJECTED)')

        for n, (c, pwm, s) in enumerate(steps):
            if not args.arm: input(f'Enter untuk motor {c} (Ctrl-C batal)... ')
            else:  # ArduSub disarm sendiri setelah tiap uji dan minta jeda 10 s; konfigurasi tidak diubah
                if n: print('  jeda 11 s (cooldown ArduSub)'); wait(None, 11)
                send(M.MAV_CMD_COMPONENT_ARM_DISARM, 1)
                ack = wait(M.MAV_CMD_COMPONENT_ARM_DISARM, 3); show('arm', ack)
                if ack != 0: return
                print(f'motor {c} dalam 2 s (Ctrl-C batal + disarm)'); wait(None, 2)
            peak, end, ack = {}, time.monotonic() + s, None
            # ArduSub: param6 harus BOARD order, param1 = nomor output mulai 0 (terukur 9 Des), dan perintah harus diulang;
            # bila berhenti datang, Pixhawk sendiri menghentikan motor ("Motor test timed out").
            while time.monotonic() < end:
                send(M.MAV_CMD_DO_MOTOR_TEST, c - 1, M.MOTOR_TEST_THROTTLE_PWM, pwm, s, 1, M.MOTOR_TEST_ORDER_BOARD)
                a = wait(M.MAV_CMD_DO_MOTOR_TEST, .2, peak)
                ack = a if a is not None else ack
            wait(None, 1.5, {})  # biarkan timeout Pixhawk menetralkan output
            show(f'motor {c}', ack)
            print(f'  output non-netral: {peak or "tidak ada"}')
            print(f'  catat arah motor {c} (maju/mundur) untuk reverse')
    finally:
        if args.arm and 'send' in locals():  # selalu disarm, juga saat Ctrl-C atau error
            for _ in range(3):
                send(M.MAV_CMD_COMPONENT_ARM_DISARM, 0)
                if wait(M.MAV_CMD_COMPONENT_ARM_DISARM, 1) == 0: print('disarm: ACCEPTED'); break
            else: print('PERINGATAN: disarm tidak terkonfirmasi, putus daya/kill fisik sekarang')
        link.close()


if __name__ == '__main__':
    main()
