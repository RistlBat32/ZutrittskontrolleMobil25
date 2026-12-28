"""Device settings chosen on the screen. Kept as a file because the card reader service reads them too."""
import json
import os

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

DEFAULTS = {"dark": False, "buzzer": True}


def load():
    try:
        saved = json.loads((settings.DATA_DIR / "preferences.json").read_text())
        return {k: bool(saved.get(k, v)) for k, v in DEFAULTS.items()}
    except (OSError, ValueError, AttributeError):
        return dict(DEFAULTS)


@csrf_exempt
@require_POST
def save(request):
    try:
        new = json.loads(request.body)
        valid = new.keys() <= DEFAULTS.keys() and all(isinstance(v, bool) for v in new.values())
    except (ValueError, AttributeError):
        valid = False
    if not valid:
        return JsonResponse({"error": "Ungültige Anfrage."}, status=400)
    result = load() | new
    path = settings.DATA_DIR / "preferences.json"
    try:
        temp = path.with_suffix(".tmp")
        with open(temp, "w") as f:
            json.dump(result, f)
            f.flush()
            os.fsync(f.fileno())
        temp.replace(path)
    except OSError as e:
        return JsonResponse({"error": str(e)}, status=500)
    return JsonResponse(result)
