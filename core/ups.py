"""Read the Waveshare UPS HAT (E) for the application, which has no access to the I2C bus:
the clock chip with the secret for the PIN sits on the same bus."""
import json
import os
import time
from pathlib import Path

ADDRESS = 0x2D


def read(bus):
    state = bus.read_i2c_block_data(ADDRESS, 0x02, 1)[0]
    vbus = bus.read_i2c_block_data(ADDRESS, 0x10, 6)
    battery = bus.read_i2c_block_data(ADDRESS, 0x20, 6)

    def word(data, i):
        return data[i] | data[i + 1] << 8

    current = word(battery, 2)
    return {
        "charging_state": "fast_charging" if state & 0x40 else "charging" if state & 0x80
        else "discharging" if state & 0x20 else "idle",
        "voltage_mV": word(vbus, 0),
        "current_mA": word(vbus, 2),
        "power_mW": word(vbus, 4),
        "battery_voltage": word(battery, 0),
        "battery_current": current - 0x10000 if current > 0x7FFF else current,
        "battery_percent": word(battery, 4),
    }


def main():
    import smbus2
    target = Path(os.environ.get("ZUKO_RUN", "/run/zuko")) / "ups.json"
    while True:
        try:
            with smbus2.SMBus(1) as bus:
                data = read(bus)
            temp = target.with_suffix(".tmp")
            temp.write_text(json.dumps(data))
            temp.chmod(0o644)
            temp.replace(target)
        except OSError as e:
            print(f"UPS not readable: {e}", flush=True)
        time.sleep(10)


if __name__ == "__main__":
    main()
