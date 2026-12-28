"""PIN screen on the kiosk; exits once the data partition is open."""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import unlock

PORT = int(os.environ.get("ZUKO_PORT", "8000"))
PAGE = (Path(__file__).parent / "pin.html").read_bytes()
MAX_BODY = 1000


class Handler(BaseHTTPRequestHandler):
    failures = 0
    opened = False

    def log_message(self, *args):
        pass

    def reply(self, status, data, content_type="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/state":
            try:
                self.reply(200, {"state": "open" if Handler.opened else unlock.state()})
            except OSError:  # no clock chip or no card partition
                self.reply(200, {"state": "hardware"})
        elif self.path == "/web/":
            self.reply(200, PAGE, "text/html; charset=utf-8")
        else:
            self.reply(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        # A custom JSON type keeps other web pages from posting here.
        if length > MAX_BODY or self.headers.get("Content-Type") != "application/json":
            return self.reply(400, {"error": "Ungültige Anfrage."})
        try:
            data = json.loads(self.rfile.read(length))
            if self.path == "/setup":
                key = unlock.setup(data["pin"])
                Handler.opened = True
                return self.reply(200, {"recovery": key})
            if self.path == "/done" and Handler.opened:
                return self.finish_up()
            if self.path == "/unlock":
                ok = unlock.unlock(data["pin"])
            elif self.path == "/recover":
                ok = unlock.recover(data["recovery"], data["pin"])
            else:
                return self.reply(404, {"error": "not found"})
        except (ValueError, KeyError, TypeError):
            return self.reply(400, {"error": "Ungültige Anfrage."})
        except (unlock.UnlockError, OSError) as e:
            return self.reply(500, {"error": str(e)})
        if ok:
            return self.finish_up()
        Handler.failures += 1
        time.sleep(min(30, 2 ** Handler.failures))
        self.reply(403, {"error": "Falsche Eingabe."})

    def finish_up(self):
        self.reply(200, {"state": "open"})
        threading.Thread(target=self.server.shutdown).start()


if __name__ == "__main__":
    try:
        unlock.finish_wipe()
    except OSError as e:
        print(f"cannot check for a pending deletion: {e}", flush=True)
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
