python3 - <<'PY'
import time
import RPi.GPIO as GPIO

pins = [12, 13, 16, 19]  # DI4, DI3, DI1, DI2
GPIO.setwarnings(False)
GPIO.setmode(GPIO.BCM)
for pin in pins:
    GPIO.setup(pin, GPIO.IN, pull_up_down=GPIO.PUD_DOWN)

print("TOGGLE contatto ora (90s)...", flush=True)
prev = None
end = time.time() + 90

while time.time() < end:
    values = tuple(int(GPIO.input(pin)) for pin in pins)
    if values != prev:
        print(time.strftime("%H:%M:%S"), dict(zip(pins, values)), flush=True)
        prev = values
    time.sleep(0.1)
PY
