"""Install signed updates from a USB stick into the inactive system slot.

The stick holds manifest.json, manifest.sig, boot.vfat and root.squashfs in a
folder named zuko-update. The new slot is booted once on trial ("tryboot") and
only becomes the default after the application has answered in it.
"""
import glob
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

DISK = os.environ.get("ZUKO_DISK", "/dev/mmcblk0p")
SELECT = Path(os.environ.get("ZUKO_SELECT", "/boot/select"))  # partition 1
RUN = Path(os.environ.get("ZUKO_RUN", "/run/zuko"))
DATA = Path(os.environ.get("ZUKO_DATA", "/data"))
KEY = os.environ.get("ZUKO_KEY", "/usr/local/lib/zuko/update.pub")
VERSION = Path(os.environ.get("ZUKO_VERSION", "/etc/zuko-version"))
CMDLINE = Path(os.environ.get("ZUKO_CMDLINE", "/proc/cmdline"))
SLOTS = {"a": {"boot.vfat": 2, "root.squashfs": 5}, "b": {"boot.vfat": 3, "root.squashfs": 6}}
CHUNK = 4 << 20
FILES = Path("/run/usb-stick")  # linked from the home folder of the kiosk
KIOSK = "kiosk"


class UpdateError(Exception):
    pass


def current_slot():
    root = int(re.search(r"root=\S*?p?(\d+)(?:\s|$)", CMDLINE.read_text()).group(1))
    return next(s for s, parts in SLOTS.items() if parts["root.squashfs"] == root)


def other(slot):
    return "b" if slot == "a" else "a"


def publish(state, **info):
    """Tell the application, which runs without privileges, what is going on."""
    tmp = RUN / "status.tmp"
    tmp.write_text(json.dumps({"state": state, **info}))
    tmp.chmod(0o644)
    tmp.replace(RUN / "status.json")


def read_manifest(folder):
    raw = (folder / "manifest.json").read_bytes()
    # Verify exactly the bytes that are parsed; the stick could change in between.
    with tempfile.TemporaryDirectory() as d:
        copy, sig = Path(d) / "m", Path(d) / "s"
        copy.write_bytes(raw)
        sig.write_bytes((folder / "manifest.sig").read_bytes())
        ok = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", KEY, "-rawin",
                             "-in", copy, "-sigfile", sig], capture_output=True).returncode == 0
    if not ok:
        raise UpdateError("Die Signatur ist ungültig.")
    return json.loads(raw)


def number(version):
    return [int(n) for n in re.findall(r"\d+", version)]


def write_slot(folder, manifest, slot, progress=lambda percent: None):
    files = manifest["files"]
    total = sum(files[name]["size"] for name in SLOTS[slot])
    done = 0
    for name, number in SLOTS[slot].items():
        size, digest = files[name]["size"], hashlib.sha256()
        device = f"{DISK}{number}"
        with open(folder / name, "rb") as src, open(device, "r+b", buffering=0) as dst:
            if dst.seek(0, os.SEEK_END) < size:
                raise UpdateError("Das Update ist zu gross für dieses Gerät.")
            dst.seek(0)
            left = size
            while left:
                block = src.read(min(CHUNK, left))
                if not block:
                    raise UpdateError("Die Update-Datei ist unvollständig.")
                digest.update(block)
                view = memoryview(block)
                while view:
                    view = view[dst.write(view):]
                left -= len(block)
                done += len(block)
                progress(done * 100 // total)
            os.fsync(dst.fileno())
            if digest.hexdigest() != files[name]["sha256"]:
                raise UpdateError("Die Update-Datei ist beschädigt.")
            # Read back from the card, not from the cache.
            os.posix_fadvise(dst.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            dst.seek(0)
            check, left = hashlib.sha256(), size
            while left:
                block = dst.read(min(CHUNK, left))
                if not block:
                    break
                check.update(block)
                left -= len(block)
            if check.digest() != digest.digest():
                raise UpdateError("Die SD-Karte hat fehlerhaft geschrieben.")


def set_default(slot):
    text = (f"[all]\ntryboot_a_b=1\nboot_partition={SLOTS[slot]['boot.vfat']}\n"
            f"[tryboot]\nboot_partition={SLOTS[other(slot)]['boot.vfat']}\n")
    subprocess.run(["mount", "-o", "remount,rw", SELECT], check=True)
    try:
        tmp = SELECT / "autoboot.tmp"
        with open(tmp, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(SELECT / "autoboot.txt")
        os.sync()
    finally:
        subprocess.run(["mount", "-o", "remount,ro", SELECT], check=True)


def backup_database(target):
    db = DATA / "app/db.sqlite3"
    if db.exists():
        with sqlite3.connect(db) as src, sqlite3.connect(DATA / "db.before-update") as dst:
            src.backup(dst)
    (DATA / "update-pending").write_text(target)
    os.sync()


def before_app():
    """After a failed trial, give the old version its own database back."""
    pending, saved = DATA / "update-pending", DATA / "db.before-update"
    if pending.exists() and pending.read_text() != current_slot():
        if saved.exists():
            db = DATA / "app/db.sqlite3"
            for suffix in ("-journal", "-wal", "-shm"):
                Path(f"{db}{suffix}").unlink(missing_ok=True)
            tmp = DATA / "app/db.restore"
            shutil.copyfile(saved, tmp)
            shutil.copystat(db, tmp)
            shutil.chown(tmp, db.stat().st_uid, db.stat().st_gid)
            tmp.replace(db)
        pending.unlink()
        os.sync()


def commit():
    """Keep the new version once the application answers."""
    pending = DATA / "update-pending"
    if not pending.exists() or pending.read_text() != current_slot():
        return
    for _ in range(120):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/api/users/", timeout=5) as r:
                if r.status == 200:
                    set_default(current_slot())
                    pending.unlink()
                    return
        except OSError:
            pass
        time.sleep(1)
    subprocess.run(["systemctl", "reboot"], check=True)  # falls back to the old slot


def sticks():
    for dev in sorted(glob.glob("/dev/disk/by-id/usb-*")):
        if subprocess.run(["blkid", "-p", "-s", "TYPE", "-o", "value", dev],
                          capture_output=True, text=True).stdout.strip() in ("vfat", "exfat"):
            yield dev


def show_files(dev):
    """Let the kiosk read lists of people from an ordinary stick while it is plugged in."""
    FILES.mkdir(exist_ok=True)
    if subprocess.run(["mount", "-o", f"ro,nosuid,nodev,noexec,uid={KIOSK},umask=077", dev, FILES]).returncode:
        return
    try:
        while os.path.exists(dev):
            time.sleep(0.5)
    finally:
        subprocess.run(["umount", "-l", FILES])


def handle(dev):
    """Offer and install the update on one stick; return when it is dealt with."""
    has_update = False
    with tempfile.TemporaryDirectory(dir=RUN) as mnt:
        if subprocess.run(["mount", "-o", "ro,nosuid,nodev,noexec", dev, mnt]).returncode:
            return
        try:
            folder = Path(mnt) / "zuko-update"
            has_update = folder.is_dir()
            if not has_update:
                return
            confirm = RUN / "request/confirm"
            confirm.unlink(missing_ok=True)
            manifest = read_manifest(folder)
            installed = VERSION.read_text().strip()
            if number(manifest["version"]) == number(installed):
                return
            if number(manifest["version"]) < number(installed):
                raise UpdateError(f"Version {manifest['version']} ist älter als die installierte Version {installed}.")
            publish("available", version=manifest["version"], current=installed)
            while not confirm.exists():
                if not os.path.exists(dev):
                    return
                time.sleep(0.5)
            confirm.unlink()
            target = other(current_slot())
            write_slot(folder, manifest, target,
                       lambda p: publish("installing", version=manifest["version"], percent=p))
            backup_database(target)
            publish("restarting", version=manifest["version"])
        finally:
            subprocess.run(["umount", mnt])
            if not has_update:
                show_files(dev)
    subprocess.run(["reboot", "0 tryboot"], check=True)
    time.sleep(600)


def watch():
    seen = set()
    publish("idle")
    while True:
        present = set(sticks())
        for dev in present - seen:
            try:
                handle(dev)
                publish("idle")
            except (UpdateError, OSError, ValueError, KeyError, sqlite3.Error) as e:
                publish("error", message=str(e))
        if seen and not present:
            publish("idle")
        seen = present
        time.sleep(2)


if __name__ == "__main__":
    {"watch": watch, "commit": commit, "before-app": before_app}[sys.argv[1]]()
