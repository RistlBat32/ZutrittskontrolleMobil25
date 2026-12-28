"""Bridge to the privileged helpers for updates and deletion (image/rootfs/usr/local/lib/zuko)."""
import json
import os
import socket
from pathlib import Path

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

RUN = Path(os.environ.get("ZUKO_RUN", "/run/zuko"))


def update_status(request):
    try:
        return JsonResponse(json.loads((RUN / "status.json").read_text()))
    except (OSError, ValueError):
        return JsonResponse({"state": "idle"})


@csrf_exempt
@require_POST
def update_confirm(request):
    try:
        (RUN / "request/confirm").touch()
    except OSError as e:
        return JsonResponse({"error": str(e)}, status=500)
    return JsonResponse({"message": "ok"})


@csrf_exempt
@require_POST
def wipe_device(request):
    """Alle Daten löschen; geprüft wird der PIN vom privilegierten Dienst."""
    try:
        pin = str(json.loads(request.body)["pin"])
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(40)
            s.connect(str(RUN / "wipe.sock"))
            s.sendall(pin.encode())
            answer = s.recv(500).decode()
    except (ValueError, KeyError, TypeError):
        return JsonResponse({"error": "Ungültige Anfrage."}, status=400)
    except OSError:
        return JsonResponse({"error": "Löschen ist zurzeit nicht möglich."}, status=503)
    if answer != "ok":
        return JsonResponse({"error": answer or "Löschen fehlgeschlagen."}, status=403)
    return JsonResponse({"message": "Alle Daten werden gelöscht. Das Gerät startet neu."})
