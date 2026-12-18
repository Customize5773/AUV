"""Switch ARM di pin header 31 Jetson Orin NX (gpiochip0 line 106, PQ.06), aman-gagal.

Switch menghubungkan pin 31 ke GND; pin memakai pull-up internal.
  tersambung ke GND        -> 1 = ARM
  lepas / kabel putus      -> 0 = OFF
  gpioget gagal (3x)       -> 0 = OFF
Jadi sambungan kendur atau putus menghentikan kapal, bukan menyalakannya.
Nilai kembalian sama dengan konvensi skrip lama (1 = ARM, 0 = OFF), hanya arti fisiknya yang dibalik.
"""
import subprocess
import time

GPIO_CHIP = "gpiochip0"
GPIO_LINE = "106"


def raw_to_switch(raw):
    """Nilai mentah pin (pull-up) -> 1 = ARM bila pin ditarik ke GND, selain itu 0 = OFF."""
    return 1 if raw == 0 else 0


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
    assert raw_to_switch(0) == 1 and raw_to_switch(1) == 0
    while True:
        print("ARM" if read_switch() else "OFF", flush=True)
        time.sleep(0.5)
