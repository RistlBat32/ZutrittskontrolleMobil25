# ZutrittskontrolleMobil25

Mobile access control ("ZuKo Mob 25"): a Raspberry Pi with a touchscreen on which people check in and out with NFC cards. The user interface is in German and only available on the device's own screen.

## What it does

- Check-in and check-out by NFC card, with LED ring and buzzer
- List of people with rank, name and times; import from Excel
- PIN at startup; all data is stored encrypted on the SD card
- Settings: dark mode, buzzer, USB update, deletion of all data, shutdown
- Updates from a USB stick, signed and with automatic return to the old version if the new one does not work

## Hardware

| Part | Connection |
|---|---|
| Raspberry Pi 3B or 3B+ | |
| Touchscreen | DSI |
| [Waveshare PN532 NFC HAT](https://www.waveshare.com/wiki/PN532_NFC_HAT) | SPI, chip select GPIO 4, reset GPIO 22, interrupt GPIO 16 |
| [Waveshare UPS HAT (E)](https://www.waveshare.com/wiki/UPS_HAT_(E)) | I2C, address 0x2d |
| Real-time clock DS1307 with coin cell | I2C; its memory also holds the secret for the PIN |
| 16 LEDs SK6812 RGBW | GPIO 12 |
| Buzzer | GPIO 13 |
| microSD card, 16 GB or more | |

## Folders

| Folder | Content |
|---|---|
| `ZutrittskontrolleMobil25/` | Django project: settings, base template, styles, scripts |
| `api/` | Requests from the user interface, Excel import, settings, updates |
| `core/` | Data model, card reader service, LEDs, buzzer, UPS |
| `frontend/` | The dashboard |
| `image/` | Everything for the system image: build, installation, updates. **See [image/README.md](image/README.md)** |
| `cad/`, `hw/` | Housing and circuit board |

## Development

The application runs on any computer; card reader, LEDs, buzzer and UPS only work on the Raspberry Pi.

```sh
python3 -m venv env
source env/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
daphne -b 127.0.0.1 -p 8000 ZutrittskontrolleMobil25.asgi:application
```

Then open <http://127.0.0.1:8000/web/>. Database, secret key and settings are created in this folder, or in the one named by `ZUKO_DATA_DIR`.

Tests:

```sh
python manage.py test api core.tests
```

To bring a change to the devices, build an update as described in [image/README.md](image/README.md).
