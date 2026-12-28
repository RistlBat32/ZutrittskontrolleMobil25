from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from api.update import RUN


@csrf_exempt
@require_POST
def shutdown_view(request):
    # zuko-shutdown.path switches the device off; the application itself has no such right
    try:
        (RUN / "request/shutdown").touch()
    except OSError:
        return HttpResponse("Herunterfahren ist nicht möglich.", status=503)
    return HttpResponse("System is shutting down...")
