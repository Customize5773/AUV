"""Loop autonomy kapal: kamera -> deteksi (gate, suar) -> aturan kontrol -> Pixhawk (MANUAL_CONTROL 10 Hz).

Default SIMULASI: kamera dan detektor jalan, perintah hanya dicetak, Pixhawk tidak disentuh.
Kirim sungguhan: --send, ketik 'jalankan', lalu switch pin 31: OFF dulu, ON = ARM dan misi mulai.
Kapal diikat / di kolam dengan kill dipegang.
Selesai saat switch OFF (atau kabel lepas), Ctrl-C, atau --seconds habis (0 = tanpa batas): netral lalu disarm.
--repeat: setelah berhenti, switch ON lagi = ulangi (tanpa ketik ulang); keluar hanya Ctrl-C.
Rekaman kamera + kotak + perintah: ~/AUV/logs/run-<waktu>.mp4 (--no-record untuk mematikan).
"""
import argparse
import glob
import pathlib
import time
import threading

from auv_autonomy.control import Params, Qualifier, Tracker, decide
from auv_autonomy.pixhawk_link import NEUTRAL, stick


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--camera', default=(glob.glob('/dev/v4l/by-id/*exploreHD*index0') or [''])[0])
    ap.add_argument('--device', default=(glob.glob('/dev/serial/by-id/*ArduPilot*') or [''])[0])
    ap.add_argument('--seconds', type=float, default=0, help='batas waktu misi, 0 = tanpa batas (berhenti lewat switch/Ctrl-C)')
    ap.add_argument('--no-record', action='store_true', help='jangan rekam mp4 ke ~/AUV/logs')
    ap.add_argument('--send', action='store_true', help='kirim ke Pixhawk (default simulasi)')
    ap.add_argument('--view', type=int, metavar='PORT', help='viewer kamera di 127.0.0.1:PORT (buka lewat SSH tunnel)')
    ap.add_argument('--engine', help='folder export model arena (mis. ~/AUV/vision-test/reports/jetson-export-arena-v3); default model gate')
    ap.add_argument('--threshold', type=float, default=.25, help='ambang skor untuk --engine')
    ap.add_argument('--no-verify', action='store_true', help='matikan verifier dua tiang oranye (untuk perbandingan)')
    ap.add_argument('--smooth', type=float, default=.4, help='0..1; kecil = x lebih halus tapi lebih lambat')
    ap.add_argument('--qual', action='store_true', help='kualifikasi: lewati gate, U-turn 180° searah jarum jam, lewati lagi, berhenti')
    ap.add_argument('--depth', type=float, default=.5, help='--qual: target kedalaman (m) sebelum misi; gate menggantung ~1 m dari permukaan')
    ap.add_argument('--dive-push', type=float, default=450., help='--qual: dorongan stick z tetap saat menyelam (0..500; z = 500 - push). 200-250 terlalu lemah (kolam 29 Des, JS_GAIN 0,5); knob kalibrasi')
    ap.add_argument('--pass-s', type=float, default=4., help='--qual: detik maju lurus setelah gate hilang (bagian belakang kapal lewat garis)')
    ap.add_argument('--repeat', action='store_true', help='--send: setelah berhenti (switch OFF/selesai) tunggu switch ON lagi dan ulangi; keluar hanya Ctrl-C')
    ap.add_argument('--max-jump', type=float, default=150., help='piksel; lompatan target lebih jauh dianggap deteksi palsu')
    for name, value in vars(Params()).items():  # semua parameter kontrol bisa diatur dari command line
        ap.add_argument('--' + name.replace('_', '-'), type=type(value), default=value)
    a = ap.parse_args()
    if a.seconds < 0:
        ap.error('--seconds harus >= 0')
    if a.qual and not .1 <= a.depth <= 2.:  # kolam 1,28-2 m; cegah salah ketik (29 Des: --depth 8.0)
        ap.error('--depth harus 0,1..2,0 m')
    if not 0 < a.dive_push <= 500:
        ap.error('--dive-push harus 0..500')
    params = Params(**{k: getattr(a, k) for k in vars(Params())})
    tracker = Tracker(a.max_jump, params.max_age, a.smooth)
    print(params, flush=True)

    from auv_autonomy.perception import YoloDetector
    detector = YoloDetector(a.camera, verify=not a.no_verify, engine=a.engine, threshold=a.threshold)
    viewer = None
    if a.view:
        from auv_autonomy.viewer import Viewer
        viewer = Viewer(a.view)
        print(f'viewer: di laptop jalankan  ssh -L {a.view}:127.0.0.1:{a.view} auv-wifi  lalu buka http://localhost:{a.view}', flush=True)
    # Preview sebelum misi (tunggu 'jalankan', switch, menyelam): loop misi belum membaca kamera.
    preview_stop = threading.Event()

    def preview():
        while not preview_stop.is_set():
            if detector.read()[1] and viewer:
                viewer.publish(detector.jpeg([]))
    pv = {}

    def start_preview():
        if viewer and not pv.get('t'):
            preview_stop.clear()
            pv['t'] = threading.Thread(target=preview, daemon=True)
            pv['t'].start()

    def stop_preview():  # detector tidak thread-safe: hentikan preview sebelum loop misi membaca kamera
        preview_stop.set()
        if pv.get('t'):
            pv.pop('t').join()
    start_preview()
    link = writer = video = None
    off_seen = False  # stop terakhir karena switch OFF: tidak perlu menunggu OFF lagi (ON cepat langsung mulai)
    if a.send:
        if input("Kapal aman & kill dipegang? ketik 'jalankan': ").strip() != 'jalankan':
            ap.exit(1, 'dibatalkan\n')
        from auv_autonomy.pixhawk_link import PixhawkLink
        link = PixhawkLink(a.device)
    try:
        while True:
            if link:
                from auv_autonomy.arm_switch import read_switch
                if not off_seen:  # setelah DONE/ABORT/--seconds: wajib OFF dulu agar tidak mulai ulang sendiri
                    print('switch pin 31: tunggu OFF...', flush=True)
                    while read_switch():
                        time.sleep(.2)
                off_seen = False
                print('OFF. Nyalakan switch (ON = ARM, misi mulai)', flush=True)
                while not (read_switch() and (time.sleep(.2) or read_switch())):  # ON dua kali berturut
                    if link.armed:  # switch OFF tapi Pixhawk masih ARM (heartbeat): disarm lagi
                        print('switch OFF tapi Pixhawk ARM: disarm', flush=True)
                        link.disarm()
                    time.sleep(.2)
                link.arm()
                print(f'permukaan: depth Pixhawk {link.zero_depth()} m -> dinolkan', flush=True)
                dived = True
                if a.qual:  # menyelam dulu: rulebook melarang naik ke permukaan; ALT_HOLD menahan kedalaman ini
                    soft = link.depth_z_min, link.depth_z_max
                    link.depth_z_min = link.depth_z_max = a.dive_push  # dorongan tetap saat menyelam (apung positif)
                    link.set_depth_target(a.depth)
                    dived = False
                    dive_end = time.monotonic() + 20
                    while time.monotonic() < dive_end and not (link.depth() is not None and link.depth() > a.depth - .15):  # lepas lebih awal: momentum (29 Des lewat 0,34 m)
                        if not read_switch():  # kill switch juga saat menyelam; finally: netral + disarm
                            print('switch OFF saat menyelam: berhenti', flush=True)
                            off_seen = True
                            break
                        link.steer(NEUTRAL, None); time.sleep(.1)
                    else:
                        dived = True  # switch OFF saat menyelam -> dived False -> loop misi dilewati
                        print(f'kedalaman {link.depth()} m (target {a.depth}): mulai kualifikasi', flush=True)
                    link.depth_z_min, link.depth_z_max = soft  # misi: koreksi depth lembut, ALT_HOLD yang menahan
            stop_preview()
            tracker = Tracker(a.max_jump, params.max_age, a.smooth)  # tiap run mulai bersih
            qual = Qualifier(params, pass_s=a.pass_s) if a.qual else None
            end, next_check = (time.monotonic() + a.seconds if a.seconds else float('inf')) if not (link and a.qual and not dived) else 0., 0.
            fps, fps_n, fps_t0, last_stamp = 0., 0, time.monotonic(), None
            while time.monotonic() < end:
                if link and time.monotonic() >= next_check:  # ponytail: gpioget ~5 Hz, cukup untuk kill lunak
                    next_check = time.monotonic() + .2
                    if not read_switch():
                        print('switch OFF: berhenti', flush=True)
                        off_seen = True
                        break
                raw, stamp = detector.read()
                detections = tracker.update(raw, stamp, detector.candidates) if stamp else []
                age = time.monotonic() - stamp if stamp else float('inf')
                heading = None
                if qual:
                    cmd, heading = qual.step(detections, age, link.get_heading() if link else None, time.monotonic())
                else:
                    cmd = decide(detections, params, age=age)
                xyzr = stick(cmd.forward, cmd.lateral, cmd.yaw)
                if stamp and stamp != last_stamp:  # hitung frame baru yang diproses, rata-rata per 1 s
                    last_stamp, fps_n = stamp, fps_n + 1
                if time.monotonic() - fps_t0 >= 1:
                    fps, fps_n, fps_t0 = fps_n / (time.monotonic() - fps_t0), 0, time.monotonic()
                seen = f"{len(raw)} det, ikut " + (' '.join(f'{d.label}@{d.x:+.0f}' for d in detections) or '-')
                if getattr(detector, 'rejected', None):
                    seen += ' | tolak: ' + ','.join(sorted(set(detector.rejected)))
                if qual:
                    seen = f'[{qual.state}{" lewat " + str(qual.passes) if qual.passes else ""}] ' + seen
                print(f'{fps:4.1f} fps  {seen:24s} -> maju {cmd.forward:+.2f} sway {cmd.lateral:+.2f} yaw {cmd.yaw:+.2f}  stick {xyzr}', flush=True)
                if viewer and stamp:
                    viewer.publish(detector.jpeg(detections))
                if not a.no_record and stamp and (writer is None or written <= (stamp - rec_t0) * 10):  # hanya frame yang jatuh jadwal 10 fps
                    frame = detector.annotate(detections, text=f'{time.strftime("%H:%M:%S")}  {fps:.1f} fps  {seen}  maju {cmd.forward:+.2f} yaw {cmd.yaw:+.2f}'
                                              + ('  SEND' if link else '  sim'))
                    if writer is None:
                        import cv2
                        video = pathlib.Path.home() / 'AUV/logs' / f'run-{time.strftime("%Y%m%d-%H%M%S")}.mp4'
                        video.parent.mkdir(parents=True, exist_ok=True)
                        writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*'mp4v'), 10, frame.shape[1::-1])
                        rec_t0, written = stamp, 0
                        print(f'REKAM: {video}', flush=True)
                    # video 10 fps mengikuti jam: frame diulang bila loop lebih lambat, sehingga durasi video = waktu nyata
                    while written <= (stamp - rec_t0) * 10:
                        writer.write(frame)
                        written += 1
                if link:  # thread link mengirim 20 Hz tetap; loop tidak perlu menunggu, tempo diatur frame kamera
                    if qual:
                        link.steer(xyzr, heading)  # pertahankan target depth; heading None = yaw dari kamera
                    else:
                        link.send(xyzr, period=0)
                if qual and qual.state in ('DONE', 'ABORT'):
                    print(f'kualifikasi {qual.state}: {qual.passes} kali lewat gate', flush=True)
                    break
            if not (a.repeat and link):
                break
            link.hold(NEUTRAL, .5)
            link.disarm()
            if writer is not None:
                writer.release()
                print(f'rekaman tersimpan: {video}', flush=True)
                writer = None
            start_preview()
            print('--repeat: berhenti & disarm. Switch OFF lalu ON untuk mulai lagi (Ctrl-C keluar)', flush=True)
    except KeyboardInterrupt:
        print('Ctrl-C: berhenti', flush=True)
    finally:
        stop_preview()
        if link:
            link.hold(NEUTRAL, .5)
            link.disarm()
            link.close()
        if viewer:
            viewer.close()
        if writer is not None:
            writer.release()
            print(f'rekaman tersimpan: {video}', flush=True)
        detector.close()


if __name__ == '__main__':
    main()
