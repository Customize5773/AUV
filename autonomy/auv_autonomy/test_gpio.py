
import subprocess
import time

GPIO_CHIP = "gpiochip0"
GPIO_OFFSET = "106"

POLL_INTERVAL = 0.02
DEBOUNCE_TIME = 0.05

output_state = 0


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

        return int(result.stdout.strip().split("=")[-1])

    except Exception as error:
        print(f"Gagal membaca GPIO: {error}")
        return None


def main():
    global output_state

    print("================================")
    print("       GPIO TOGGLE TEST")
    print("================================")
    print("Physical Pin : 31")
    print("GPIO Offset  : 106")
    print("Initial State: 0")
    print("--------------------------------")

    previous_input = read_gpio()

    if previous_input is None:
        return

    try:
        while True:
            current_input = read_gpio()

            if current_input is None:
                time.sleep(POLL_INTERVAL)
                continue

            # Trigger ketika GPIO berubah HIGH menjadi LOW
            if previous_input == 1 and current_input == 0:

                time.sleep(DEBOUNCE_TIME)

                # Pastikan sinyal LOW stabil
                confirmed_input = read_gpio()

                if confirmed_input == 0:
                    output_state = 1 - output_state

                    print(
                        f"TRIGGER GND | OUTPUT = {output_state}"
                    )

                    # Tunggu sampai GND dilepas
                    while True:
                        release_state = read_gpio()

                        if release_state == 1:
                            break

                        time.sleep(POLL_INTERVAL)

            previous_input = current_input
            time.sleep(POLL_INTERVAL)

    except KeyboardInterrupt:
        print("\nPengujian dihentikan.")


if __name__ == "__main__":
    main()
