#!/bin/bash
# Create a complete SD card image for one device, to be written with write-card.sh.
# Usage: image/make-card.sh HOSTNAME FOLDER   (needs make-device.sh HOSTNAME first)
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); work=${ZUKO_WORK:-/home/${SUDO_USER:-$(id -un)}/zuko-build}
d=$work/devices/$1; to=$2; card=$work/card.img; trap 'rm -f "$card"' EXIT
rm -f "$card"; truncate -s 14G "$card"; sfdisk -q "$card" < "$here/install/layout.sfdisk"
put() { dd if="$1" of="$card" bs=1M seek="$2" conv=notrunc,sparse status=none; }
put "$d/select.vfat" 4; put "$work/out/zuko-update/boot.vfat" 68; put "$work/out/zuko-update/root.squashfs" 580
# Up to 32 MiB into the data partition, which must read as blank for the PIN setup
truncate -s $((8806 * 1048576)) "$card"
umask 077; xz -T0 -1 -c "$card" > "$to/$1.img.xz"
cp "$here/install/layout.sfdisk" "$here/write-card.sh" "$to/"
(cd "$to"; sha256sum "$1.img.xz" layout.sfdisk > SHA256SUMS); ls -l "$to/$1.img.xz"
