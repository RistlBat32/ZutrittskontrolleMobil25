"""Delete all data on request of the application, only with the right PIN."""
import os
import shutil
import socket
import subprocess
import time

import unlock

SOCKET = os.environ.get("ZUKO_WIPE_SOCKET", "/run/zuko/wipe.sock")


def serve(server, reboot):
    failures = 0
    while True:
        conn, _ = server.accept()
        with conn:
            conn.settimeout(5)
            try:
                if unlock.pin_is_correct(conn.recv(100).decode()):
                    unlock.request_wipe()
                    conn.sendall(b"ok")
                    return reboot()
                failures += 1
                time.sleep(min(30, 2 ** failures))
                conn.settimeout(5)
                conn.sendall("Falscher PIN.".encode())
            except (unlock.UnlockError, OSError, ValueError) as e:
                try:
                    conn.sendall(str(e).encode())
                except OSError:
                    pass


if __name__ == "__main__":
    if os.path.exists(SOCKET):
        os.unlink(SOCKET)
    with socket.socket(socket.AF_UNIX) as s:
        os.umask(0o177)
        s.bind(SOCKET)
        shutil.chown(SOCKET, "zuko")
        s.listen()
        serve(s, lambda: subprocess.run(["systemctl", "reboot"], check=True))
