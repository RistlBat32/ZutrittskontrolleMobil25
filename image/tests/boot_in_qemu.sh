#!/bin/bash
# image/tests/boot_in_qemu.sh DEVICE [a|b] - boot the built image as an emulated Pi 3.
# The emulator resets when the hardware watchdog is armed, so its driver is left out here.
# No clock chip, display or card reader exist there, so the PIN step cannot be completed.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); work=${ZUKO_WORK:-/home/${SUDO_USER:-$(id -un)}/zuko-build}
dev=$work/devices/$1; slot=${2:-a}; q=$work/qemu; out=$work/out/zuko-update
[ "$slot" = a ] && root=580 || root=4678
mkdir -p "$q"; rm -f "$q/card"; truncate -s 32G "$q/card"
sfdisk -q "$q/card" < "$here/../install/layout.sfdisk"
put() { dd if="$1" of="$q/card" bs=1M seek="$2" conv=notrunc,sparse status=none; }
put "$dev/select.vfat" 4; put "$out/root.squashfs" "$root"
for f in kernel8.img initramfs8 bcm2710-rpi-3-b.dtb cmdline_$slot.txt; do mcopy -n -o -i "$out/boot.vfat" "::$f" "$q/"; done
append="$(sed 's/quiet loglevel=3//; s/console=tty1//' "$q/cmdline_$slot.txt") console=ttyAMA1,115200 console=ttyAMA0,115200 dwc_otg.fiq_fsm_enable=0 systemd.journald.forward_to_console=1 initcall_blacklist=bcm2835_wdt_driver_init"
exec qemu-system-aarch64 -M raspi3b -kernel "$q/kernel8.img" -initrd "$q/initramfs8" -dtb "$q/bcm2710-rpi-3-b.dtb" \
    -append "$append" -drive file="$q/card",format=raw,if=sd -display none -serial file:"$q/serial.log" -serial file:"$q/serial1.log" \
    -netdev user,id=n,hostfwd=tcp:127.0.0.1:2222-:22,hostfwd=tcp:127.0.0.1:2280-:8000 -device usb-net,netdev=n
