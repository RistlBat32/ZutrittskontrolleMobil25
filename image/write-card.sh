#!/bin/bash
# Usage: sudo bash write-card.sh IMAGE.img.xz /dev/sdX   (the whole card, not a partition)
set -euo pipefail
cd "$(dirname "$0")"; img=${1:?Usage: sudo bash write-card.sh IMAGE.img.xz /dev/sdX}; dev=${2:?/dev/sdX is missing}; mib=8806
no() { echo "$1 Nothing written."; exit 1; }
command -v sfdisk >/dev/null && command -v xz >/dev/null || no "sfdisk or xz is not installed."
[ "$(lsblk -dno TYPE "$dev")" = disk ] || no "$dev is not a whole disk."
size=$(blockdev --getsz "$dev")
[ "$size" -ge 29000000 ] || no "$dev is smaller than 16 GB."
[ "$size" -le 270000000 ] || no "$dev is larger than 128 GB and probably not the SD card."
lsblk -nro MOUNTPOINT "$dev" | grep -qxE '/|/boot|/boot/efi|/home|\[SWAP\]' && no "$dev belongs to this computer's system."
sha256sum -c SHA256SUMS
lsblk -o NAME,SIZE,TRAN,MODEL,FSTYPE,LABEL,MOUNTPOINT "$dev"
read -rp "Erase $dev completely? Type yes: " a; [ "$a" = yes ] || no "Stopped."
for p in "$dev"?*; do umount "$p" 2>/dev/null || true; done
echo "Writing, this takes several minutes..."
xz -dc "$img" | dd of="$dev" bs=4M iflag=fullblock oflag=direct status=progress
sfdisk -q --no-reread --force --wipe never "$dev" < layout.sfdisk   # the data partition fills this card
sync; blockdev --flushbufs "$dev"
echo "Verifying..."
# The partition table depends on the size of the card; its other sectors lie at 578, 4677 and 8773 MiB
{ cmp -l <(xz -dc "$img" | tail -c +1048577) <(dd if="$dev" bs=1M skip=1 count=$((mib - 1)) status=none) || true; } \
    | awk '{ m = int(($1 - 1) / 1048576) + 1; if (m != 578 && m != 4677 && m != 8773) { bad = 1; exit } } END { exit bad }' \
    || { echo "ERROR: the card does not hold what was written. Try again or use another card."; exit 1; }
sfdisk -V -q "$dev" >/dev/null; [ "$(sfdisk -d "$dev" | grep -c start=)" = 7 ] && echo "OK: card is correct. You can remove it."
