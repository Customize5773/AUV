
import time
import sys
import select
import Jetson.GPIO as GPIO

from pixhawk_link import PixhawkLink

link = None

# GPIO push button
BUTTON_PIN = 11  # Physical BOARD pin 11

# Heading control
TOLERANCE = 3.0
STABLE_TIME = 2.0
TIMEOUT = 60.0
SEND_PERIOD = 0.1
READ_PERIOD = 0.5


def heading_error(target, current):
    return (target - current + 180) % 360 - 180


def wait_heading_zero():
    """
    Menunggu salah satu input:
    1. Push button GPIO 11
    2. Ketik 'jalankan' di terminal
    """

    print("\n=== HEADING ZERO ===")
    print("Tekan push button GPIO 11")
    print("ATAU ketik 'jalankan' lalu Enter.")
    print("Menunggu input...")

    previous_state = GPIO.HIGH

    while True:
        # Periksa push button (aktif LOW)
        button_state = GPIO.input(BUTTON_PIN)

        if previous_state == GPIO.HIGH and button_state == GPIO.LOW:
            time.sleep(0.05)  # Debounce

            if GPIO.input(BUTTON_PIN) == GPIO.LOW:
                print("\nPUSH BUTTON DITEKAN.")
                return

        previous_state = button_state

        # Periksa input terminal tanpa memblokir pembacaan GPIO
        ready, _, _ = select.select([sys.stdin], [], [], 0.05)

        if ready:
            command = sys.stdin.readline().strip().lower()

            if command == "jalankan":
                print("\nPERINTAH JALANKAN DITERIMA.")
                return

            print("Input tidak valid. Ketik 'jalankan'.")

        time.sleep(0.01)


try:
    # Inisialisasi GPIO
    GPIO.setmode(GPIO.BOARD)
    GPIO.setup(
        BUTTON_PIN,
        GPIO.IN,
        pull_up_down=GPIO.PUD_UP
    )

    # Koneksi Pixhawk
    link = PixhawkLink()

    # Menunggu heading zero
    wait_heading_zero()

    # Ambil heading aktual sebagai referensi baru
    heading_offset = link.get_heading()

    print("\n================================")
    print("HEADING ZERO BERHASIL")
    print(f"HEADING OFFSET : {heading_offset:.1f}°")
    print("HEADING RELATIF: 0.0°")
    print("================================")

    # Masukkan target relatif
    target = float(
        input("\nMasukkan target heading relatif (0-359): ")
    )

    if not -180 <= target <= 180:
        raise ValueError("Target harus -180 sampai +180")

    # Konversi target relatif menjadi heading absolut Pixhawk
    target_absolute = (heading_offset + target) % 360

    print(f"\nTARGET RELATIF : {target:.1f}°")
    print(f"TARGET PIXHAWK : {target_absolute:.1f}°")

    # Konfirmasi keselamatan sebelum ARM
    confirm = input(
        "\nKapal di air, area aman, kill siap? "
        "ketik 'arm': "
    ).strip().lower()

    if confirm != "arm":
        print("Pengujian dibatalkan.")

    else:
        print("\nARMING...")
        link.arm()

        print("\nMENGENDALIKAN HEADING...")

        start = time.monotonic()
        next_send = start
        next_read = start
        stable_since = None

        while True:
            now = time.monotonic()

            if now - start >= TIMEOUT:
                print("\nTIMEOUT: target belum tercapai.")
                break

            # Kirim target absolut setiap 100 ms
            if now >= next_send:
                link.send_heading_target(target_absolute)
                next_send = now + SEND_PERIOD

            # Baca heading aktual setiap 0,5 detik
            if now >= next_read:
                current_absolute = link.get_heading(timeout=0.5)

                # Konversi heading aktual menjadi relatif
                current_relative = (current_absolute - heading_offset + 180) % 360 - 180

                error = heading_error(target, current_relative)

                if abs(error) <= TOLERANCE:
                    if stable_since is None:
                        stable_since = now

                    stable_duration = now - stable_since
                    status = "MENUJU KONFIRMASI"

                    if stable_duration >= STABLE_TIME:
                        status = "TARGET TERCAPAI"

                else:
                    stable_since = None
                    stable_duration = 0
                    status = "MENUJU TARGET"

                print(
                    f"HEADING REAL: {current_relative:6.1f}° | "
                    f"TARGET: {target:6.1f}° | "
                    f"ERROR: {error:6.1f}° | "
                    f"STATUS: {status:<20}",
                    end="\r",
                    flush=True
                )

                if (
                    stable_since is not None
                    and stable_duration >= STABLE_TIME
                ):
                    print("\nHEADING BERHASIL DICAPAI.")
                    break

                next_read = now + READ_PERIOD

            time.sleep(0.01)

except KeyboardInterrupt:
    print("\nPengujian dihentikan pengguna.")

finally:
    if link:
        if link.armed:
            link.disarm()
        link.close()

    GPIO.cleanup()

    print("PROGRAM SELESAI.")
