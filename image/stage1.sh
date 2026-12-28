set -e
export DEBIAN_FRONTEND=noninteractive LC_ALL=C
printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d; chmod +x /usr/sbin/policy-rc.d
apt-get update -q
apt-get install -y -q --no-install-recommends chromium cage python3-smbus2 python3-psutil python3-spidev python3-rpi-lgpio python3-venv python3-dev gcc cryptsetup-bin nftables i2c-tools util-linux-extra
python3 -m venv --system-site-packages /opt/zuko/env
/opt/zuko/env/bin/pip install -q --no-cache-dir -r /tmp/requirements.txt smbus2 rpi_ws281x==5.0.0
apt-get clean
/opt/zuko/env/bin/python -c 'import django,channels,daphne,whitenoise,openpyxl,requests,rpi_ws281x,psutil,spidev,smbus2; print("imports ok", django.__version__)'
