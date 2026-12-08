"""Uji arah thruster di meja (checklist langkah 7): satu kanal sekali, PWM kecil, durasi pendek.

Default SIMULASI: hanya mencetak perintah, tidak membuka port. Kirim sungguhan hanya dengan --send
DAN mengetik 'jalankan' di terminal. Memakai MAV_CMD_DO_MOTOR_TEST ArduSub: Pixhawk sendiri
mematikan motor setelah timeout; tidak meng-arm, tidak mengubah parameter atau mode.
Wajib: baling-baling dilepas, satu orang memegang kill fisik.
"""
import argparse
import pathlib
import time

N, NEUTRAL, MAX_DELTA, MAX_SECONDS = 7, 1500, 50, 2.0  # batas checklist: <=1550 us, <=2 s


def plan(channels, delta, seconds):
    """Daftar (motor 1-based, pwm, detik). Menolak nilai di luar batas, bukan memotongnya."""
    if not 0 < delta <= MAX_DELTA: raise ValueError(f'delta harus 1..{MAX_DELTA} us')
    if not 0 < seconds <= MAX_SECONDS: raise ValueError(f'durasi harus 0..{MAX_SECONDS} s')
    if not channels or any(not 1 <= c <= N for c in channels): raise ValueError(f'kanal harus 1..{N}')
    return [(c, NEUTRAL + delta, seconds) for c in channels]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('device')
    ap.add_argument('--channels', type=int, nargs='+', default=list(range(1, N + 1)))
    ap.add_argument('--delta', type=int, default=30, help='us di atas 1500 (maks 50)')
    ap.add_argument('--seconds', type=float, default=1.5)
    ap.add_argument('--send', action='store_true', help='kirim sungguhan (default simulasi)')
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
    if not args.device.startswith('/dev/serial/by-id/') or not pathlib.Path(args.device).is_char_device():
        ap.error('need an existing /dev/serial/by-id/ device')
    if input("Baling-baling dilepas & kill dipegang? ketik 'jalankan': ").strip() != 'jalankan':
        ap.exit(1, 'dibatalkan\n')
    from pymavlink import mavutil
    link = mavutil.mavlink_connection(args.device, baud=115200, autoreconnect=False)
    try:
        if link.wait_heartbeat(timeout=5) is None:
            ap.exit(1, 'no heartbeat\n')
        for c, pwm, s in steps:
            input(f'Enter untuk motor {c} (Ctrl-C batal)... ')
            link.mav.command_long_send(link.target_system, link.target_component,
                                       mavutil.mavlink.MAV_CMD_DO_MOTOR_TEST, 0,
                                       c, mavutil.mavlink.MOTOR_TEST_THROTTLE_PWM, pwm, s, 1, 0, 0)
            end, peak, ack = time.monotonic() + s + 2, {}, None
            while time.monotonic() < end:  # ACK, alasan penolakan, dan PWM yang benar-benar keluar
                o = link.recv_match(type=['COMMAND_ACK', 'STATUSTEXT', 'SERVO_OUTPUT_RAW'], blocking=True, timeout=.5)
                if not o: continue
                t = o.get_type()
                if t == 'COMMAND_ACK' and o.command == mavutil.mavlink.MAV_CMD_DO_MOTOR_TEST: ack = o.result
                elif t == 'STATUSTEXT': print('  pixhawk:', o.text)
                elif t == 'SERVO_OUTPUT_RAW':
                    for i in range(1, 17):
                        v = getattr(o, f'servo{i}_raw', 0)
                        if v and v != NEUTRAL: peak[i] = max(peak.get(i, 0), v)
            print(f'motor {c}:', 'ACCEPTED' if ack == 0 else f'result={"no ack" if ack is None else ack} (4=FAILED, 1=TEMP_REJECTED)')
            print(f'  output non-netral: {peak or "tidak ada"}')
            print(f'  catat arah motor {c} (maju/mundur) untuk reverse')
    finally:
        link.close()


if __name__ == '__main__':
    main()
