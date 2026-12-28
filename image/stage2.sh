#!/bin/bash
# Runs inside the image: turn the installed packages into the ZuKo system.
set -euo pipefail
export LC_ALL=C DEBIAN_FRONTEND=noninteractive
# The image is not built on a Raspberry Pi, so do not pick drivers from this machine
echo 'MODULES=most' > /etc/initramfs-tools/conf.d/zuko
sed -i 's/^MODULES=.*/MODULES=most/' /etc/initramfs-tools/initramfs.conf
rm -f /etc/initramfs-tools/conf.d/*dep*
[ -s /var/lib/apt/lists/lock ] || apt-get update -q
dpkg --configure -a
apt-get install -y -q --no-install-recommends overlayroot
id pi >/dev/null 2>&1 || useradd -m -s /bin/bash pi
usermod -G adm,sudo,video pi  # no i2c: the clock chip holds the secret for the PIN
# Pi OS keeps this account disabled until its first-boot wizard has run
usermod -s /bin/bash pi
rm -f /etc/ssh/sshd_config.d/rename_user.conf
id kiosk >/dev/null 2>&1 || useradd -m -s /usr/sbin/nologin -G video,render,input kiosk
id zuko >/dev/null 2>&1 || useradd -r -s /usr/sbin/nologin zuko
usermod -G "" zuko
ln -sfn /run/usb-stick /home/kiosk/USB-Stick
rm -f /etc/sudoers.d/010_pi-nopasswd /etc/sudoers.d/zuko
chown root:root /etc/nftables.conf
mkdir -p /data /boot/select

cd /opt/zuko/app
ZUKO_DATA_DIR=/tmp /opt/zuko/env/bin/python manage.py collectstatic --noinput --clear | tail -1
rm -f /tmp/secret_key
/opt/zuko/env/bin/python -m compileall -q /opt/zuko/app

# Only what the kiosk needs may run
for unit in bluetooth hciuart avahi-daemon.service avahi-daemon.socket ModemManager wpa_supplicant triggerhappy \
    rpi-eeprom-update userconfig sshswitch regenerate_ssh_host_keys cloud-init-local cloud-init-network cloud-config \
    cloud-final cloud-init-main rpcbind.socket rpcbind nfs-client.target apt-daily.timer apt-daily-upgrade.timer \
    man-db.timer e2scrub_all.timer fstrim.timer dphys-swapfile rpi-zram-writeback.timer NetworkManager-wait-online getty@tty1 \
    systemd-growfs-root rpi-resize-swap-file; do
    systemctl mask "$unit" >/dev/null 2>&1 || true
done
systemctl enable ssh nftables zuko-provision zuko-unlock zuko-app zuko-nfc zuko-kiosk zuko-update zuko-commit zuko-wipe zuko-ups zuko-shutdown.path
systemctl set-default multi-user.target
rm -f /etc/ssh/ssh_host_* /etc/xdg/autostart/*
ln -sf /usr/share/zoneinfo/Europe/Zurich /etc/localtime

cat > /etc/fstab <<F
proc /proc proc defaults 0 0
/dev/mmcblk0p1 /boot/select vfat ro,umask=077,nodev,nosuid,noexec 0 2
F
mkdir -p /etc/systemd/journald.conf.d
printf '[Journal]\nStorage=volatile\nRuntimeMaxUse=20M\n' > /etc/systemd/journald.conf.d/zuko.conf
printf 'overlayroot="tmpfs:recurse=0"\n' > /etc/overlayroot.local.conf
printf 'squashfs\noverlay\n' >> /etc/initramfs-tools/modules
printf 'adiantum\nnhpoly1305\ni2c-dev\n' > /etc/modules-load.d/zuko.conf
printf 'blacklist bluetooth\nblacklist btusb\nblacklist hci_uart\nblacklist brcmfmac\n' > /etc/modprobe.d/zuko.conf
# USB: no driver module except for sticks. The network chip's and the keyboard driver are
# built into the kernel; the latter is switched off by initcall_blacklist below.
awk '$2 ~ /^usb:/ {print $3}' /lib/modules/*-v8/modules.alias | sort -u | grep -vE '^(uas|usb_storage|ums_.*)$' \
    | sed 's|.*|install & /bin/false|' > /etc/modprobe.d/zuko-usb.conf
[ "$(wc -l < /etc/modprobe.d/zuko-usb.conf)" -gt 200 ]

cat > /boot/firmware/config.txt <<F
arm_64bit=1
auto_initramfs=1
display_auto_detect=1
dtoverlay=vc4-kms-v3d
max_framebuffers=2
disable_fw_kms_setup=1
disable_overscan=1
disable_splash=1
dtparam=i2c_arm=on
dtparam=spi=on
dtoverlay=i2c-rtc,ds1307
dtoverlay=disable-bt
dtoverlay=disable-wifi
[boot_partition=2]
cmdline=cmdline_a.txt
[boot_partition=3]
cmdline=cmdline_b.txt
F
# No "ro" here: overlayroot would then make the RAM layer read-only as well.
for s in a:5 b:6; do
    echo "console=tty1 root=/dev/mmcblk0p${s#*:} rootfstype=squashfs rootwait quiet loglevel=3 vt.global_cursor_default=0 cfg80211.ieee80211_regdom=CH initcall_blacklist=hid_init" > "/boot/firmware/cmdline_${s%:*}.txt"
done
rm -f /boot/firmware/cmdline.txt /boot/firmware/*2712* /boot/firmware/bcm2711* /boot/firmware/bcm2712*
apt-get purge -y -q 'linux-image-*-rpi-2712' >/dev/null || true
apt-get purge -y -q gcc python3-dev >/dev/null; apt-get autoremove -y -q --purge >/dev/null; apt-get clean
update-initramfs -c -k "$(ls /lib/modules | grep v8)"
systemd-analyze verify /etc/systemd/system/zuko-*.service 2>&1 | grep -i zuko || true
rm -f /usr/sbin/policy-rc.d; rm -rf /var/lib/apt/lists/* /root/.cache /tmp/*
truncate -s 0 /etc/machine-id
ls -l /boot/firmware | awk '{print $5,$9}'
