#!/bin/bash
# Test, build, sign and check an update. Usage: sudo bash image/release.sh VERSION [FOLDER]
# With FOLDER, for example a mounted USB stick, the finished zuko-update folder is copied there.
set -euo pipefail
version=${1:?Usage: sudo bash image/release.sh VERSION [FOLDER]}; to=${2:-}
[ "$(id -u)" = 0 ] || { echo "Run this with sudo." >&2; exit 1; }
[ -z "$to" ] || [ -d "$to" ] || { echo "$to does not exist." >&2; exit 1; }
here=$(cd "$(dirname "$0")" && pwd)
export ZUKO_WORK=${ZUKO_WORK:-/home/${SUDO_USER:-$(id -un)}/zuko-build} PYTHONDONTWRITEBYTECODE=1
root=$ZUKO_WORK/mnt; out=$ZUKO_WORK/out/zuko-update

for t in test_update.py test_unlock.py; do echo "$t: $(python3 "$here/tests/$t")"; done
echo "test_pin_page.mjs: $(node "$here/tests/test_pin_page.mjs")"
bash "$here/build.sh" "$version" > "$ZUKO_WORK/build.log" 2>&1 || { tail -20 "$ZUKO_WORK/build.log"; echo "BUILD FAILED, see $ZUKO_WORK/build.log" >&2; exit 1; }
# The application's tests run with the packages that are in the image
chroot "$root" /bin/bash -c 'cd /opt/zuko/app && ZUKO_DATA_DIR=/tmp /opt/zuko/env/bin/python manage.py test api core.tests'
chroot "$root" /opt/zuko/env/bin/python -c "
import sys, unittest.mock as m
sys.modules['RPi'] = m.MagicMock(); sys.modules['RPi.GPIO'] = m.MagicMock(); sys.path.insert(0, '/opt/zuko/app/core')
import nfc_service; print('card reader service: ok')"

check() {
    ZUKO_KEY=$root/usr/local/lib/zuko/update.pub python3 - "$here/rootfs/usr/local/lib/zuko" "$1" <<'P'
import hashlib, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import update
folder = Path(sys.argv[2])
for name, info in update.read_manifest(folder)["files"].items():  # also checks the signature
    with open(folder / name, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != info["sha256"]:
            sys.exit(f"{name} is damaged in {folder}")
print("signature and checksums ok:", folder)
P
}
check "$out"
if [ -n "$to" ]; then
    rm -rf "$to/zuko-update"; mkdir "$to/zuko-update"; cp "$out"/* "$to/zuko-update/"; sync; check "$to/zuko-update"
fi
echo "Version $version is ready."
