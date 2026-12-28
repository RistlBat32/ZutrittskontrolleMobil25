#!/bin/bash
# Create one device's identity and its boot-selection partition.
# Usage: image/make-device.sh HOSTNAME   (existing keys and passwords are reused)
set -euo pipefail
name=$1; [[ $name =~ ^[A-Za-z0-9-]{1,63}$ ]] || { echo "invalid host name" >&2; exit 1; }
work=${ZUKO_WORK:-/home/${SUDO_USER:-$(id -un)}/zuko-build}; d=$work/devices/$name
umask 077; mkdir -p "$d/zuko" "$d/tmp-boot"
[ -f "$d/ssh_login_key" ] || ssh-keygen -q -t ed25519 -N '' -C "$name" -f "$d/ssh_login_key"
[ -f "$d/zuko/ssh_host_ed25519_key" ] || { ssh-keygen -q -t ed25519 -N '' -C "$name" -f "$d/zuko/ssh_host_ed25519_key"; mv "$d/zuko/ssh_host_ed25519_key.pub" "$d/"; }
[ -f "$d/password" ] || openssl rand -base64 15 > "$d/password"
openssl passwd -6 -stdin < "$d/password" > "$d/zuko/password-hash"
cp "$d/ssh_login_key.pub" "$d/zuko/authorized_keys"; echo "$name" > "$d/zuko/hostname"
printf '[all]\ntryboot_a_b=1\nboot_partition=2\n[tryboot]\nboot_partition=3\n' > "$d/autoboot.txt"
rm -f "$d/select.vfat"; truncate -s 64M "$d/select.vfat"; # FAT32 as on Raspberry Pi OS cards: with FAT16 a Pi 3B+ did not start
mkfs.vfat -F 32 -s 1 -h 8192 -n ZUKOSELECT "$d/select.vfat" >/dev/null
mcopy -i "$d/select.vfat" "$work/bootcode.bin" "$d/autoboot.txt" ::
mcopy -s -i "$d/select.vfat" "$d/zuko" ::
# Startup files as a fallback, in case the firmware ignores autoboot.txt
for f in $(mdir -b -i "$work/out/zuko-update/boot.vfat" ::/ | sed 's|^::/||' | grep -E '^(kernel8.img|initramfs8|start.elf|fixup.dat|bcm2710-rpi-3-b-plus.dtb|bcm2710-rpi-3-b.dtb|config.txt|cmdline.*|overlays)/?$'); do
    mcopy -s -n -o -i "$work/out/zuko-update/boot.vfat" "::${f%/}" "$d/tmp-boot/"
done
mcopy -s -i "$d/select.vfat" "$d"/tmp-boot/* ::; rm -r "$d/tmp-boot"
mdir -b -s -i "$d/select.vfat" ::
