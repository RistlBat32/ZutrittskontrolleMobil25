#!/bin/bash
# Prepare an old device for replacement over SSH. Usage: image/install/run.sh IP HOSTNAME
# ZUKO_SSH_OPTS may hold extra ssh options, for example a ProxyCommand.
# Nothing is erased until the device is rebooted. Needs make-device.sh HOSTNAME first.
set -euo pipefail
ip=$1; name=$2; here=$(cd "$(dirname "$0")" && pwd); work=${ZUKO_WORK:-/home/${SUDO_USER:-$(id -un)}/zuko-build}
out=$work/out/zuko-update; d=$work/devices/$name; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
r() { ssh ${ZUKO_SSH_OPTS:-} -i ~/.ssh/zuko_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=8 -o UserKnownHostsFile="$work/devices/known_hosts_old" -o StrictHostKeyChecking=accept-new "pi@$ip" "$@"; }
r 'grep -q "3 Model B Plus" /proc/device-tree/model && grep -q bookworm /etc/os-release && [ "$(lsblk -no FSTYPE /dev/mmcblk0p2)" = ext4 ]' || { echo "not an old ZuKo device" >&2; exit 1; }
# The old software cuts the UPS power at every reboot, which would interrupt the installation
r 'printf "#!/bin/sh\nexit 0\n" | sudo tee /usr/local/bin/manage_ups >/dev/null; sudo chmod 755 /usr/local/bin/manage_ups; sudo rm -rf /zuko-install; sudo mkdir -m 700 /zuko-install'
put() { r "sudo tee '$1' >/dev/null"; }
size=$(stat -c %s "$out/root.squashfs"); pad=$(( (1048576 - size % 1048576) % 1048576 ))
{ cat "$out/root.squashfs"; head -c $pad /dev/zero; } | tee >(sha256sum | sed 's/-$/root.squashfs/' > "$T/root") | put /zuko-install/root.squashfs
put /zuko-install/boot.vfat < "$out/boot.vfat"; put /zuko-install/select.vfat < "$d/select.vfat"
put /zuko-install/layout.sfdisk < "$here/layout.sfdisk"
while [ ! -s "$T/root" ]; do sleep 0.2; done
{ cat "$T/root"; (cd "$out"; sha256sum boot.vfat); (cd "$d"; sha256sum select.vfat); } | put /zuko-install/SHA256SUMS
put /usr/local/share/zuko-convert.sh < "$here/convert.sh"
put /etc/initramfs-tools/hooks/zuko < "$here/hook"; put /etc/initramfs-tools/scripts/local-premount/zuko < "$here/premount"
r 'set -e; sync; cd /; sudo sh -c "cd /zuko-install && sha256sum -c SHA256SUMS"
sudo chmod 755 /etc/initramfs-tools/hooks/zuko /etc/initramfs-tools/scripts/local-premount/zuko
sudo update-initramfs -u -k "$(uname -r)" 2>&1 | tail -3
lsinitramfs /boot/firmware/initramfs8 | grep -E "zuko/convert.sh|zuko/bin/(sfdisk|resize2fs|e2fsck)|local-premount/zuko"
[ "$(lsinitramfs /boot/firmware/initramfs8 | grep -cE "zuko/convert.sh|zuko/bin/(sfdisk|resize2fs|e2fsck)|local-premount/zuko")" = 5 ]
sudo touch /zuko-install/ready; sync'
echo "READY: a reboot of $ip now erases it and installs $name"
