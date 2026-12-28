#!/bin/sh
# Replace the old system on the SD card. Runs in the initramfs of the old
# system, before its root is mounted. DISK must end so that ${DISK}2 is a partition.
# Everything up to "point of no return" leaves the old system bootable.
DISK=${DISK:-/dev/mmcblk0p}
CARD=${CARD:-/dev/mmcblk0}
PAYLOAD=zuko-install                 # folder in the old root
OLD_ROOT_GIB=14
STAGE_MIB=20480                      # staging area, inside the later data partition
MIB=1048576
mnt=/zuko-mnt

say() { echo "zuko-install: $*"; echo "zuko-install: $*" > /dev/kmsg 2>/dev/null; }
give_up() { say "$*; starting the old system"; umount $mnt 2>/dev/null; exit 0; }
sum() { dd if="$1" bs=$MIB skip="$2" count="$3" 2>/dev/null | sha256sum | cut -d' ' -f1; }

mkdir -p $mnt
mount -t ext4 -o ro ${DISK}2 $mnt || give_up "cannot read the old system"
[ -f $mnt/$PAYLOAD/ready ] || give_up "no payload"
umount $mnt

[ "$(cat /sys/class/block/$(basename $CARD)/size)" -ge $((28 * 1024 * 2048)) ] || give_up "SD card is too small"
e2fsck -fy ${DISK}2; [ $? -le 1 ] || give_up "old file system is damaged"
resize2fs ${DISK}2 ${OLD_ROOT_GIB}G || give_up "cannot shrink the old file system"

mount -t ext4 -o ro ${DISK}2 $mnt || give_up "cannot read the old system"
[ $(( $(stat -c %b $mnt/$PAYLOAD/root.squashfs) )) -gt 0 ] || give_up "payload is incomplete"
pos=$STAGE_MIB
for f in select.vfat boot.vfat root.squashfs; do
    # Files are padded to whole MiB when the payload is made.
    n=$(( $(stat -c %s $mnt/$PAYLOAD/$f) / MIB ))
    say "staging $f"
    dd if=$mnt/$PAYLOAD/$f of=$CARD bs=$MIB seek=$pos conv=notrunc 2>/dev/null || give_up "cannot stage $f"
    sync; echo 3 > /proc/sys/vm/drop_caches
    want=$(grep " $f\$" $mnt/$PAYLOAD/SHA256SUMS | cut -d' ' -f1)
    [ -n "$want" ] && [ "$(sum $CARD $pos $n)" = "$want" ] || give_up "$f is damaged"
    eval "at_${f%%.*}=$pos; n_${f%%.*}=$n; want_${f%%.*}=$want"
    pos=$((pos + n))
done
end=$pos
cp $mnt/$PAYLOAD/layout.sfdisk /layout.sfdisk && [ -s /layout.sfdisk ] || give_up "no partition layout"
umount $mnt || give_up "old file system is busy"

# ---- point of no return ----
put() {  # name, target MiB
    eval "from=\$at_$1; n=\$n_$1; want=\$want_$1"
    for try in 1 2 3; do
        say "writing $1 ($try)"
        dd if=$CARD of=$CARD bs=$MIB skip=$from seek=$2 count=$n conv=notrunc 2>/dev/null
        sync; echo 3 > /proc/sys/vm/drop_caches
        [ "$(sum $CARD $2 $n)" = "$want" ] && return 0
    done
    say "FAILED to write $1; write the SD card on a PC"; sleep 3600
}
put root 580
put boot 68
put select 4
sfdisk --no-reread --force --wipe never $CARD < /layout.sfdisk || { say "FAILED to partition"; sleep 3600; }
# Remove the old data and the staging copy; the first MiB must read as zero for setup.
dd if=/dev/zero of=$CARD bs=$MIB seek=8774 count=16 conv=notrunc 2>/dev/null
dd if=/dev/zero of=$CARD bs=$MIB seek=$STAGE_MIB count=$((end - STAGE_MIB)) conv=notrunc 2>/dev/null
sync
say "done"
[ -n "$ZUKO_TEST" ] || { sleep 3; reboot -f; sleep 5; echo b > /proc/sysrq-trigger; }
