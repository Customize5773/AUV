"""Switch ARM di pin header 31 Jetson Orin NX (gpiochip0 line 106, PQ.06), aman-gagal.

Switch (biasa + magnet, seri) menghubungkan pin 31 ke GND; pull-up 10k eksternal ke 3.3V.
  pin HIGH (switch terbuka)   -> 1 = ARM
  pin LOW  (switch tertutup)  -> 0 = DISARM
  gpioget gagal (3x)          -> 0 = DISARM
PERINGATAN (diminta pengguna 18 Des): TIDAK aman-gagal. Kabel switch putus/lepas -> pull-up -> HIGH -> ARM.
Periksa kabel sebelum tiap --send; kill switch fisik tetap dipegang.
"""
import subprocess
import time

GPIO_CHIP = "gpiochip0"
GPIO_LINE = "106"


def raw_to_switch(raw):
    """Nilai mentah pin -> 1 = ARM bila HIGH, 0 = DISARM bila LOW."""
    return 1 if raw == 1 else 0


def read_switch(retries=3):
    for _ in range(retries):
        try:
            out = subprocess.run(
                ["gpioget", "--bias=pull-up", GPIO_CHIP, GPIO_LINE],
                capture_output=True, text=True, check=True, timeout=1
            ).stdout
            raw = int(out.strip().split("=")[-1])
            if raw in (0, 1):
                return raw_to_switch(raw)
        except (subprocess.SubprocessError, ValueError, OSError):
            pass
        time.sleep(0.02)  # mis. line sedang dibaca proses lain
    return 0


if __name__ == "__main__":
    assert raw_to_switch(1) == 1 and raw_to_switch(0) == 0
    while True:
        print("ARM" if read_switch() else "DISARM", flush=True)
        time.sleep(0.5)
