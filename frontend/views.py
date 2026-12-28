import re
import socket
from pathlib import Path

from django.shortcuts import render

from api.preferences import load


def device():
    """Number 3 is the device named ZuKoMob253."""
    name = socket.gethostname()
    number = re.fullmatch(r"ZuKoMob25(\d)", name)
    try:
        version = Path("/etc/zuko-version").read_text().strip()
    except OSError:
        version = "Entwicklung"
    return {"name": name, "number": number and number[1], "version": version}


def dashboard(request):
    return render(request, "frontend/dashboard.html", {"preferences": load(), "device": device()})
