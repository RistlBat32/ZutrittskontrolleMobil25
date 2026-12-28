# GPIO-Bibliothek laden
import RPi.GPIO as GPIO
import json
import os
import time

BUZZER_PIN=13


def init():
    
    # BCM-Nummerierung verwenden
    GPIO.setmode(GPIO.BCM)
    
    GPIO.setup(BUZZER_PIN, GPIO.OUT)

def enabled():
    """Read at every beep, so the switch in the settings works at once."""
    try:
        with open(os.path.join(os.environ.get("ZUKO_DATA_DIR", "."), "preferences.json")) as f:
            return json.load(f).get("buzzer") is not False
    except (OSError, ValueError, AttributeError):
        return True


def beep(duration=0.2):
    # When muted, still wait: the light patterns are timed by the beeps
    GPIO.output(BUZZER_PIN, enabled())
    time.sleep(duration)
    GPIO.output(BUZZER_PIN, False)


if __name__ == "__main__":
    init()
    beep()
