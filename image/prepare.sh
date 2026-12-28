#!/bin/bash
# Create the system tree that build.sh needs from the original Raspberry Pi OS.
# Usage: sudo bash image/prepare.sh   (run it again after a restart of the computer: it then only mounts the tree)
set -euo pipefail
# For a newer Raspberry Pi OS Lite (64-bit), change both lines; the checksum is on the download page
url=https://downloads.raspberrypi.com/raspios_lite_arm64/images/raspios_lite_arm64-2026-12-24/2026-12-24-raspios-trixie-arm64-lite.img.xz
sum=32c714792587ada27dc9fb56fce9fe6f5232705d2321635ee6866078427e8e34

here=$(cd "$(dirname "$0")" && pwd); work=${ZUKO_WORK:-/home/${SUDO_USER:-$(id -un)}/zuko-build}
root=$work/mnt; image=$work/work.img; base=$work/${url##*/}; loop=
[ "$(id -u)" = 0 ] || { echo "Run this with sudo." >&2; exit 1; }
for c in curl xz parted losetup resize2fs mksquashfs mcopy mkfs.vfat openssl python3; do
    command -v $c >/dev/null || { echo "$c is missing, see image/README.md" >&2; exit 1; }
done
[ "$(uname -m)" = aarch64 ] || [ -e /proc/sys/fs/binfmt_misc/qemu-aarch64 ] || { echo "qemu for aarch64 is missing, see image/README.md" >&2; exit 1; }
mountpoint -q "$root" && { echo "$root is already mounted."; exit 0; }
mkdir -p "$root"

attach() {
    loop=$(losetup -Pf --show "$1")
    [ -z "${2:-}" ] || { e2fsck -fp "${loop}p2"; resize2fs "${loop}p2"; }
    mount "${loop}p2" "$root"; mount "${loop}p1" "$root/boot/firmware"
    mount --bind /proc "$root/proc"; mount --bind /dev "$root/dev"
    mount -t tmpfs tmpfs "$root/var/cache/apt/archives"; mkdir -p "$root/var/cache/apt/archives/partial"
}
undo() { umount -R "$root" 2>/dev/null || true; [ -z "$loop" ] || losetup -d "$loop"; echo "FAILED, nothing is mounted." >&2; }
trap undo ERR

if [ -f "$image" ]; then attach "$image"; echo "Mounted the existing tree at $root"; exit 0; fi
[ -f "$base" ] || curl -fL -o "$base" "$url"
echo "$sum  $base" | sha256sum -c -
# work.img only gets its name once it is complete
xz -dc "$base" | dd of="$image.part" bs=4M iflag=fullblock conv=sparse status=none
truncate -s 5G "$image.part"; parted -s "$image.part" resizepart 2 100%
attach "$image.part" grow
cp "$here/stage1.sh" "$here/../requirements.txt" "$root/tmp/"
chroot "$root" bash /tmp/stage1.sh
cp "$root/boot/firmware/bootcode.bin" "$work/"   # for make-device.sh
mv "$image.part" "$image"; rm "$base"
echo "Ready: $root"
