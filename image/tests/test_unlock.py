"""Run as root: python3 tests/test_unlock.py (uses a temporary file, no real device)."""
import os
import subprocess
import sys
import tempfile

tmp = tempfile.TemporaryDirectory()
disk, nvram = f"{tmp.name}/disk", f"{tmp.name}/nvram"
os.environ.update(ZUKO_DATA_DEVICE=disk, ZUKO_NVRAM=nvram, ZUKO_MAPPER="zuko-test")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../rootfs/usr/local/lib/zuko"))
import unlock  # noqa: E402


def blank(first=b"\0"):
    with open(disk, "wb") as f:
        f.write(first)
        f.truncate(64 << 20)
    with open(nvram, "wb") as f:
        f.write(b"\x20" * 56)


def close():
    subprocess.run(["cryptsetup", "close", "zuko-test"], check=True)


blank(b"old data")
assert unlock.state() == "damaged"
try:
    unlock.setup("12345666")
    raise SystemExit("formatted a partition that was not blank")
except unlock.UnlockError:
    pass

blank()
assert unlock.state() == "setup"
for bad in ("123456", "1234567", "abcdefgh", "123456789"):
    try:
        unlock.setup(bad)
        raise SystemExit("accepted a bad new PIN")
    except unlock.UnlockError:
        pass
recovery = unlock.setup("12345666")
close()
assert unlock.state() == "pin"
assert not unlock.unlock("00000000")
assert unlock.unlock("12345666")
close()

with open(nvram, "r+b") as f:  # battery died
    f.write(b"\xff" * 56)
assert unlock.state() == "recovery"
assert not unlock.unlock("12345666")
assert not unlock.recover("AAAA-BBBB", "65432111")
assert unlock.recover(recovery.lower(), "65432111")
close()
assert unlock.state() == "pin"
assert not unlock.unlock("12345666")
assert unlock.unlock("65432111")

# deletion: needs the PIN, survives an interruption, leaves a blank device
assert not unlock.pin_is_correct("12345666")
assert unlock.pin_is_correct("65432111")
close()
unlock.finish_wipe()
assert unlock.state() == "pin"  # nothing requested, nothing deleted
unlock.request_wipe()
assert not unlock.unlock("65432111")
unlock.finish_wipe()
assert unlock.state() == "setup"
try:
    unlock.open_volume(unlock.recovery_key(recovery))
    raise SystemExit("the recovery key still works after deletion")
except unlock.UnlockError as e:
    assert "not a valid LUKS device" in str(e)
unlock.setup("11111111")
close()

# a device set up by an older version, with 6 digits, still opens
secret = unlock.read_secret()
unlock.checked(unlock.cryptsetup("luksChangeKey", "--key-slot", "0", *unlock.RECOVERY_KDF, disk,
                                 key=unlock.pin_key(secret, "11111111"), new_key=unlock.pin_key(secret, "222222")))
assert unlock.unlock("222222")
close()
unlock.checked(unlock.cryptsetup("luksChangeKey", "--key-slot", "0", *unlock.RECOVERY_KDF, disk,
                                 key=unlock.pin_key(secret, "222222"), new_key=unlock.pin_key(secret, "11111111")))

# the socket the application talks to
import socket  # noqa: E402
import threading  # noqa: E402
import wipe_server  # noqa: E402

server = socket.socket(socket.AF_UNIX)
server.bind(f"{tmp.name}/sock")
server.listen()
rebooted = threading.Event()
threading.Thread(target=wipe_server.serve, args=(server, rebooted.set), daemon=True).start()


def ask(pin):
    with socket.socket(socket.AF_UNIX) as c:
        c.connect(f"{tmp.name}/sock")
        c.sendall(pin.encode())
        return c.recv(200).decode()


assert ask("99999999") == "Falscher PIN." and not unlock.wipe_requested()
assert ask("11111111") == "ok" and rebooted.wait(2) and unlock.wipe_requested()
print("ok")
