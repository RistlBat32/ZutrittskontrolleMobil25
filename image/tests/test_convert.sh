#!/bin/bash
# sudo image/tests/test_convert.sh - converts a simulated 30 GB card (sparse file, about 200 MB used).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); T=$(mktemp -d "${TMPDIR:-/tmp}/convertXXXX"); L=
trap 'umount $T/m 2>/dev/null || true; [ -n "$L" ] && losetup -d $L; rm -rf $T /zuko-mnt /layout.sfdisk' EXIT
truncate -s 30G $T/card; printf '4MiB,512MiB,c\n516MiB,+,83\n' | sfdisk -q $T/card
L=$(losetup -Pf --show $T/card); mkdir $T/m
mkfs.vfat ${L}p1 >/dev/null; mkfs.ext4 -q -E lazy_itable_init=1,lazy_journal_init=1 ${L}p2
mount ${L}p2 $T/m; echo OLD-PERSONAL-DATA > $T/m/names; mkdir $T/m/zuko-install; P=$T/m/zuko-install
head -c 2M /dev/urandom > $P/select.vfat; head -c 20M /dev/urandom > $P/boot.vfat; head -c 60M /dev/urandom > $P/root.squashfs
cp $here/../install/layout.sfdisk $P/; (cd $P; sha256sum *.vfat *.squashfs > SHA256SUMS); cp $P/SHA256SUMS $T/sums
run() { env ZUKO_TEST=1 CARD=$L DISK=${L}p sh $here/../install/convert.sh > $T/log 2>&1; }
old_intact() { mount -o ro ${L}p2 $T/m; grep -q OLD $T/m/names; umount $T/m; }

umount $T/m; run; grep -q "no payload" $T/log; old_intact; echo "without payload: old system kept"

mount ${L}p2 $T/m; touch $P/ready; cp $P/root.squashfs $T/good; printf 'X' | dd of=$P/root.squashfs bs=1 seek=5000 conv=notrunc 2>/dev/null
umount $T/m; run; grep -q "root.squashfs is damaged" $T/log; old_intact; echo "damaged payload: old system kept"

mount ${L}p2 $T/m; cp $T/good $P/root.squashfs; umount $T/m; run || { cat $T/log; exit 1; }
grep -q 'zuko-install: done' $T/log || { cat $T/log; exit 1; }
partprobe $L; sleep 1
check() { [ "$(head -c $2 ${L}p$1 | sha256sum | cut -d' ' -f1)" = "$(grep " $3" $T/sums | cut -d' ' -f1)" ] && echo "p$1 correct"; }
check 1 2M select.vfat; check 2 20M boot.vfat; check 5 60M root.squashfs
[ "$(head -c 16M ${L}p7 | tr -d '\0' | wc -c)" = 0 ] && echo "data partition blank"
[ "$(dd if=$L bs=1M skip=20480 count=90 2>/dev/null | tr -d '\0' | wc -c)" = 0 ] && echo "staging area cleared"
