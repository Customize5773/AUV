
import subprocess
import time

GPIO_CHIP = "gpiochip0"
GPIO_OFFSET = "106"
POLL_INTERVAL = 0.2


def read_gpio():
    try:
        result = subprocess.run(
            [
                "gpioget",
                "--bias=pull-up",
                GPIO_CHIP,
                GPIO_OFFSET
            ],
            capture_output=True,
            text=True,
            check=True
        )

        value = int(result.stdout.strip().split("=")[-1])

        if value not in (0, 1):
            raise ValueError("Nilai GPIO tidak valid")

        # Balik logika:
        # GND (LOW) = 1
        # Terputus (HIGH) = 0
        return 1 if value == 0 else 0

    except Exception as error:
        print(f"\nGagal membaca GPIO: {error}")
        return None


def main():
    print("================================")
    print("       GPIO SWITCH TEST")
    print("================================")
    print("Physical Pin : 31")
    print("GPIO Offset  : 106")
    print("================================")

    previous_value = None

    try:
        while True:
            value = read_gpio()

            if value is not None and value != previous_value:
                if value == 1:
                    print("GPIO = 1 | CONNECTED TO GND")
                else:
                    print("GPIO = 0 | DISCONNECTED")

                previous_value = value

            time.sleep(POLL_INTERVAL)

    except KeyboardInterrupt:
        print("\nPengujian dihentikan.")


if __name__ == "__main__":
    main()
