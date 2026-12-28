#!/bin/bash
# Install the current build on one device over SSH, like the USB update; data is kept.
# Usage: bash image/update-ssh.sh IP HOSTNAME   (afterwards somebody must enter the PIN on the device)
set -euo pipefail
ip=${1:?Usage: bash image/update-ssh.sh IP HOSTNAME}; name=${2:?HOSTNAME is missing}
work=${ZUKO_WORK:-/home/$(id -un)/zuko-build}; d=$work/devices/$name; out=$work/out/zuko-update
known=$(mktemp); trap 'rm -f "$known"' EXIT
echo "$ip $(cut -d' ' -f1,2 "$d/ssh_host_ed25519_key.pub")" > "$known"   # only this device is accepted
dev() { ssh -F none -i "$d/ssh_login_key" -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=5 -o UserKnownHostsFile="$known" -o StrictHostKeyChecking=yes "pi@$ip" "$@"; }
root() { { cat "$d/password"; cat; } | dev 'sudo -k -S -p "" bash -s'; }   # runs stdin as root

want=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["version"])' "$out/manifest.json")
[ "$(dev hostname)" = "$name" ]
[ "$(dev cat /etc/zuko-version)" != "$want" ] || { echo "$name already has $want"; exit 0; }
case $(dev 'grep -o "root=/dev/mmcblk0p[56]" /proc/cmdline') in
    *5) boot=3 system=6 slot=b;; *6) boot=2 system=5 slot=a;; *) echo "unknown system area" >&2; exit 1;;
esac
write() {
    { cat "$d/password" "$out/$1"; } | dev "sudo -k -S -p '' sh -c 'cat > /dev/mmcblk0p$2; sync'"
    n=$(stat -c %s "$out/$1")
    [ "$(sha256sum < "$out/$1")" = "$(echo "echo 3 > /proc/sys/vm/drop_caches; head -c $n /dev/mmcblk0p$2 | sha256sum" | root)" ] \
        || { echo "$1 is damaged on $name, the device keeps its version" >&2; exit 1; }
}
write boot.vfat $boot; write root.squashfs $system; echo "$name: written and verified in slot $slot"
root <<R
cd /usr/local/lib/zuko
if mountpoint -q /data; then python3 -B -c 'import update; update.backup_database("$slot")'; fi
(sleep 1; reboot '0 tryboot') >/dev/null 2>&1 &
R
sleep 25; now=
for i in $(seq 60); do now=$(dev cat /etc/zuko-version 2>/dev/null) && break; sleep 3; done
[ "$now" = "$want" ] || { echo "$name runs ${now:-nothing, it is not back}" >&2; exit 1; }
sleep 12
if dev 'curl -s http://127.0.0.1:8000/state' | grep -q '"setup"'; then
    # Without a PIN the application never starts, so nothing else would keep the version
    echo 'cd /usr/local/lib/zuko; python3 -B -c "import update; update.set_default(update.current_slot())"' | root
    echo "$name runs $want (no PIN set yet)"
else
    echo "$name runs $want on trial. Enter the PIN and leave the device on for one minute, or it goes back to the old version."
fi
