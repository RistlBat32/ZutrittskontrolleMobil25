#!/bin/bash
# Turn the prepared image tree into signed update files. Usage: sudo image/build.sh VERSION [repack|boot-only]
set -euo pipefail
version=$1
here=$(cd "$(dirname "$0")" && pwd); repo=$(dirname "$here")
work=${ZUKO_WORK:-/home/${SUDO_USER:-$(id -un)}/zuko-build}; root=$work/mnt; out=$work/out/zuko-update; key=$work/keys/update.key
mountpoint -q "$root" || { echo "$root is not mounted, run image/prepare.sh first" >&2; exit 1; }
if [ ! -f "$key" ]; then
    # Devices only accept updates signed with the key they were installed with
    [ "${ZUKO_NEW_KEY:-}" = 1 ] || { echo "$key is missing. Restore it from the backup; see image/README.md" >&2; exit 1; }
    install -d -m 0700 "$work/keys"; openssl genpkey -algorithm ed25519 -out "$key"; chmod 600 "$key"
fi
if [ "${2:-}" = repack ]; then  # only templates and Python files of the app changed
    tar -C "$repo" --exclude=__pycache__ --mode=u=rwX,go=rX -c ZutrittskontrolleMobil25 api core frontend | tar -x --no-same-owner -C "$root/opt/zuko/app"
elif [ "${2:-}" != boot-only ]; then
rm -rf "$root/opt/zuko/app"; mkdir -p "$root/opt/zuko/app" "$out"
tar -C "$repo" --exclude=__pycache__ -c manage.py ZutrittskontrolleMobil25 api core frontend | tar -x --no-same-owner -C "$root/opt/zuko/app"
cp -r --no-preserve=ownership "$here/rootfs/." "$root/"
# The repository may sit on a file system with odd permissions
chmod -R u=rwX,go=rX "$root/opt/zuko/app" "$root/usr/local/lib/zuko"
(cd "$here/rootfs" && find . -type f -print0) | (cd "$root" && xargs -0 chmod 0644)
chmod 0755 "$root/usr/local/lib/zuko/provision.sh" "$root/usr/local/lib/zuko/kiosk.sh" "$root/usr/lib/systemd/system-shutdown/ups-off"
(cd "$here/rootfs" && find . -mindepth 1 -type d -print0) | (cd "$root" && xargs -0 chmod 0755)
chmod 0755 "$root/opt/zuko" "$root/etc/systemd/system" "$root/etc/ssh/sshd_config.d" "$root/etc/sudoers.d" "$root/usr/lib/systemd/system-shutdown"
openssl pkey -in "$key" -pubout -out "$root/usr/local/lib/zuko/update.pub"
echo "$version" > "$root/etc/zuko-version"
cp "$here/stage2.sh" "$root/tmp/"; chroot "$root" bash /tmp/stage2.sh
fi
# Used if the firmware does not know the [boot_partition] filter
cp "$root/boot/firmware/cmdline_a.txt" "$root/boot/firmware/cmdline.txt"

rm -f "$out/boot.vfat"
if [ "${2:-}" != boot-only ]; then rm -f "$out/root.squashfs"
mksquashfs "$root" "$out/root.squashfs" -comp zstd -Xcompression-level 15 -noappend -quiet -no-progress \
    -wildcards -e 'proc/*' 'sys/*' 'dev/*' 'run/*' 'tmp/*' 'boot/firmware/*' 'var/cache/apt/*' 'lost+found'
fi
truncate -s 248M "$out/boot.vfat"; mkfs.vfat -F 32 -s 4 -n ZUKOBOOT "$out/boot.vfat" >/dev/null
mcopy -s -i "$out/boot.vfat" "$root"/boot/firmware/* ::
python3 - "$out" "$version" <<'P'
import hashlib, json, sys
from pathlib import Path
out = Path(sys.argv[1]); files = {}
for name in ("boot.vfat", "root.squashfs"):
    with open(out / name, "rb") as f:
        files[name] = {"size": (out / name).stat().st_size, "sha256": hashlib.file_digest(f, "sha256").hexdigest()}
(out / "manifest.json").write_text(json.dumps({"version": sys.argv[2], "files": files}))
P
openssl pkeyutl -sign -inkey "$key" -rawin -in "$out/manifest.json" -out "$out/manifest.sig"
ls -l "$out"
