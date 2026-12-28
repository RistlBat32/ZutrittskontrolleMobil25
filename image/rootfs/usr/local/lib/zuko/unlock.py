"""Open the encrypted data partition with a PIN and a secret held in the RTC chip.

The LUKS passphrase is HMAC(secret, PIN): a copied SD card lacks the secret, so
its PIN cannot be guessed. A recovery key in a second slot covers a dead RTC
battery.
"""
import base64
import hashlib
import hmac
import os
import re
import secrets
import subprocess
import zlib

DEVICE = os.environ.get("ZUKO_DATA_DEVICE", "/dev/mmcblk0p7")
NVRAM = os.environ.get("ZUKO_NVRAM", "/sys/bus/nvmem/devices/ds1307_nvram0/nvmem")
MAPPER = os.environ.get("ZUKO_MAPPER", "zuko-data")
MAGIC = b"ZK1"
WIPE = b"WIPE"  # replaces the secret while a deletion is under way
RECORD = len(MAGIC) + 32 + 4
# Slow on purpose, about 2 s on a Pi 3: whoever takes the whole device can read
# the secret, and then only this and the length of the PIN stand in the way.
PIN_KDF = ["--pbkdf", "argon2id", "--pbkdf-memory", "196608", "--pbkdf-parallel", "4", "--pbkdf-force-iterations", "5"]
# The recovery key has 160 random bits, so a slow KDF adds nothing.
RECOVERY_KDF = ["--pbkdf", "pbkdf2", "--pbkdf-force-iterations", "1000"]


class UnlockError(Exception):
    pass


def read_secret():
    """Return the secret, or None if the RTC memory does not hold a valid one."""
    with open(NVRAM, "rb") as f:
        record = f.read(RECORD)
    body, crc = record[:-4], record[-4:]
    if not body.startswith(MAGIC) or zlib.crc32(body).to_bytes(4, "big") != crc:
        return None
    return body[len(MAGIC):]


def write_secret(secret):
    body = MAGIC + secret
    with open(NVRAM, "r+b", buffering=0) as f:
        f.write(body + zlib.crc32(body).to_bytes(4, "big"))
    if read_secret() != secret:
        raise UnlockError("Der Uhrenchip speichert das Geheimnis nicht.")


def check_pin(pin, new=False):
    # Devices set up before version 2026.12.28-5 keep their 6 digits until the PIN is set again
    if not re.fullmatch(r"[0-9]{8}" if new else r"[0-9]{6}|[0-9]{8}", pin):
        raise UnlockError("Der PIN muss aus 8 Ziffern bestehen.")


def pin_key(secret, pin):
    return hmac.new(secret, pin.encode(), hashlib.sha256).hexdigest().encode()


def recovery_key(text):
    return re.sub(r"[^A-Z2-7]", "", text.upper()).encode()


def cryptsetup(*args, key, new_key=None):
    """Run cryptsetup; keys go through pipes, never through arguments or files."""
    fds = []
    try:
        for value in (key, new_key):
            if value is not None:
                r, w = os.pipe()
                os.write(w, value)
                os.close(w)
                fds.append(r)
        cmd = ["cryptsetup", "--batch-mode", f"--key-file=/dev/fd/{fds[0]}", *args]
        if new_key is not None:
            cmd.append(f"/dev/fd/{fds[1]}")
        return subprocess.run(cmd, pass_fds=fds, capture_output=True, text=True)
    finally:
        for fd in fds:
            os.close(fd)


def checked(result):
    if result.returncode:
        raise UnlockError(result.stderr.strip() or "cryptsetup ist fehlgeschlagen.")


def pin_is_correct(pin):
    check_pin(pin)
    secret = read_secret()
    return secret is not None and cryptsetup(
        "open", "--test-passphrase", "--type", "luks2", DEVICE, key=pin_key(secret, pin)).returncode == 0


def request_wipe():
    """Destroy the secret now; finish_wipe() clears the partition at the next start."""
    with open(NVRAM, "r+b", buffering=0) as f:
        f.write(WIPE.ljust(RECORD, b"\0"))
    if not wipe_requested():
        raise UnlockError("Der Uhrenchip lässt sich nicht löschen.")


def wipe_requested():
    with open(NVRAM, "rb") as f:
        return f.read(RECORD) == WIPE.ljust(RECORD, b"\0")


def finish_wipe():
    if not wipe_requested():
        return
    # Not supported by every card; the zeros below are what counts.
    subprocess.run(["blkdiscard", "-f", DEVICE], capture_output=True)
    with open(DEVICE, "r+b", buffering=0) as f:
        for _ in range(32):  # both LUKS headers and all key slots
            f.write(bytes(1 << 20))
        os.fsync(f.fileno())
    with open(NVRAM, "r+b", buffering=0) as f:
        f.write(bytes(RECORD))


def state():
    """setup: blank partition; pin: normal start; recovery: RTC secret is lost."""
    secret = read_secret()  # first: without the clock chip nothing below can work
    if subprocess.run(["cryptsetup", "isLuks", DEVICE]).returncode == 0:
        return "pin" if secret else "recovery"
    with open(DEVICE, "rb") as f:
        if any(f.read(1 << 20)):
            # Could be damaged data: never format it automatically.
            return "damaged"
    return "setup"


def open_volume(key):
    result = cryptsetup("open", "--type", "luks2", DEVICE, MAPPER, key=key)
    if result.returncode == 2:
        return False
    checked(result)
    return True


def unlock(pin):
    check_pin(pin)
    secret = read_secret()
    return secret is not None and open_volume(pin_key(secret, pin))


def setup(pin):
    """Create the encrypted partition and return the recovery key to write down."""
    check_pin(pin, new=True)
    if state() != "setup":
        raise UnlockError("Die Datenpartition ist nicht leer.")
    recovery = base64.b32encode(secrets.token_bytes(20)).decode()
    secret = secrets.token_bytes(32)
    write_secret(secret)
    key = pin_key(secret, pin)
    checked(cryptsetup(
        "luksFormat", "--type", "luks2", "--cipher", "xchacha20,aes-adiantum-plain64",
        "--key-size", "256", "--sector-size", "4096", *PIN_KDF, DEVICE, key=key))
    checked(cryptsetup("luksAddKey", *RECOVERY_KDF, DEVICE, key=key, new_key=recovery.encode()))
    if not open_volume(key):
        raise UnlockError("Die neue Datenpartition lässt sich nicht öffnen.")
    subprocess.run(["mkfs.ext4", "-q", "-L", "zuko-data", f"/dev/mapper/{MAPPER}"], check=True)
    return "-".join(recovery[i:i + 4] for i in range(0, len(recovery), 4))


def recover(text, pin):
    """Open with the recovery key and bind the data to a new RTC secret and PIN."""
    check_pin(pin, new=True)
    recovery = recovery_key(text)
    if not open_volume(recovery):
        return False
    secret = secrets.token_bytes(32)
    write_secret(secret)
    # Slot 0 is the PIN, slot 1 the recovery key.
    subprocess.run(["cryptsetup", "--batch-mode", "luksKillSlot", DEVICE, "0", "--key-file=-"],
                   input=recovery, capture_output=True)
    checked(cryptsetup("luksAddKey", "--key-slot", "0", *PIN_KDF, DEVICE,
                       key=recovery, new_key=pin_key(secret, pin)))
    return True
