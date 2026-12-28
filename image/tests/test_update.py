"""python3 image/tests/test_update.py (works on temporary files only)."""
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

tmp = tempfile.TemporaryDirectory()
T = Path(tmp.name)
for d in ("run/request", "select", "data/app", "stick"):
    (T / d).mkdir(parents=True)
os.environ.update(ZUKO_DISK=f"{T}/p", ZUKO_SELECT=f"{T}/select", ZUKO_RUN=f"{T}/run", ZUKO_DATA=f"{T}/data",
                  ZUKO_KEY=f"{T}/pub", ZUKO_CMDLINE=f"{T}/cmdline", ZUKO_VERSION=f"{T}/version")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../rootfs/usr/local/lib/zuko"))
import update  # noqa: E402

subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", T / "key"], check=True)
subprocess.run(["openssl", "pkey", "-in", T / "key", "-pubout", "-out", T / "pub"], check=True)
stick = T / "stick"
content = {"boot.vfat": os.urandom(5 << 20), "root.squashfs": os.urandom((9 << 20) + 4096)}
for name, data in content.items():
    (stick / name).write_bytes(data)
manifest = {"version": "2", "files": {n: {"size": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in content.items()}}
(stick / "manifest.json").write_text(json.dumps(manifest))
subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", T / "key", "-rawin", "-in", stick / "manifest.json",
                "-out", stick / "manifest.sig"], check=True)
for n in (2, 3, 5, 6):
    (T / f"p{n}").write_bytes(b"old" + bytes(12 << 20))


def fails(call):
    try:
        call()
    except update.UpdateError as e:
        return str(e)
    raise SystemExit("expected an UpdateError")


for root, slot in (("/dev/mmcblk0p5", "a"), ("/dev/mmcblk0p6", "b")):
    (T / "cmdline").write_text(f"console=tty1 root={root} ro quiet\n")
    assert update.current_slot() == slot
(T / "cmdline").write_text("root=/dev/mmcblk0p5 ro\n")

good = update.read_manifest(stick)
seen = []
update.write_slot(stick, good, "b", seen.append)
assert seen[-1] == 100
assert (T / "p3").read_bytes().startswith(content["boot.vfat"])
assert (T / "p6").read_bytes().startswith(content["root.squashfs"])
assert (T / "p2").read_bytes().startswith(b"old") and (T / "p5").read_bytes().startswith(b"old")

(stick / "root.squashfs").write_bytes(content["root.squashfs"][:-1] + b"\0\0"[:1])
if (stick / "root.squashfs").read_bytes() != content["root.squashfs"]:
    assert "beschädigt" in fails(lambda: update.write_slot(stick, good, "b"))
(stick / "root.squashfs").write_bytes(content["root.squashfs"][:-100])
assert "unvollständig" in fails(lambda: update.write_slot(stick, good, "b"))
(stick / "manifest.json").write_text(json.dumps({**manifest, "version": "3"}))
assert "Signatur" in fails(lambda: update.read_manifest(stick))

# a failed trial restores the database, a successful one keeps it
db = T / "data/app/db.sqlite3"


def names():
    with sqlite3.connect(db) as c:
        return [r[0] for r in c.execute("select name from t")]


with sqlite3.connect(db) as c:
    c.execute("create table t(name)")
    c.execute("insert into t values('kept')")
update.backup_database("b")
with sqlite3.connect(db) as c:
    c.execute("insert into t values('from trial')")
(T / "cmdline").write_text("root=/dev/mmcblk0p6 ro\n")
update.before_app()
assert names() == ["kept", "from trial"]
(T / "cmdline").write_text("root=/dev/mmcblk0p5 ro\n")
update.before_app()
assert names() == ["kept"] and not (T / "data/update-pending").exists()

# versions: a newer one is offered, the same one ignored, an older one refused
assert update.number("2026.12.28") < update.number("2026.12.28-2") < update.number("2026.12.28-10") < update.number("2027.1.1")
(stick / "manifest.json").write_text(json.dumps(manifest))
from unittest import mock  # noqa: E402
offered = []


def offer(state, **info):
    offered.append(state)
    (T / "run/request/confirm").touch()


def try_stick(installed, has_update=True):
    offered.clear()
    (T / "version").write_text(installed)
    calls = []
    folder = T / "mnt" / ("zuko-update" if has_update else "other")
    subprocess.run(["rm", "-rf", T / "mnt"], check=True)
    folder.parent.mkdir()
    folder.symlink_to(stick)
    real = subprocess.run

    def run(cmd, **kw):
        if cmd[0] == "openssl":
            return real(cmd, **kw)
        calls.append(cmd[0])
        return mock.Mock(returncode=0)

    with mock.patch("update.tempfile.TemporaryDirectory", side_effect=lambda dir=None: (
            mock.MagicMock(__enter__=lambda s: str(T / "mnt")) if dir else tempfile._real(dir=dir))), \
            mock.patch("update.subprocess.run", run), mock.patch("update.publish", offer), \
            mock.patch("update.write_slot"), mock.patch("update.backup_database"), mock.patch("update.time.sleep"), \
            mock.patch("update.show_files", lambda dev: calls.append("show")):
        update.handle(str(T))
    return calls


tempfile._real = tempfile.TemporaryDirectory
assert "reboot" in try_stick("1") and offered == ["available", "restarting"]
assert "reboot" not in try_stick("2") and not offered
assert "älter" in fails(lambda: try_stick("3")) and not offered
assert try_stick("1", has_update=False)[-1] == "show" and not offered
print("ok")
