from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils.timezone import now
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.db import transaction
from django.db.models import Q
from core.models import AdA, NFCChip
from django.utils.timezone import localtime

from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync

import json
import time
import openpyxl

from .update import RUN

try:
    import psutil
except ImportError:
    psutil = None

@csrf_exempt
@require_POST
def checkin_checkout(request):
    if request.method == "POST":
        data = json.loads(request.body)
        nfc_id = data.get("nfc_id")

        try:
            # NFC-Chip suchen
            nfc_chip = NFCChip.objects.get(nfc_id=nfc_id)
            ada = nfc_chip.ada

            if not ada:
                # NFC-Karte existiert, aber ist keinem AdA zugewiesen
                message = f"NFC-Karte {nfc_id} ist nicht zugewiesen. Jetzt registrieren?"
                send_websocket_message("warning", message, nfc_id)
                return JsonResponse({"error": message, "message_type": "warning", "nfc_id": nfc_id}, status=200)

        except NFCChip.DoesNotExist:
            # NFC-Karte existiert nicht -> Registrierung ermöglichen
            message = f"NFC-Karte {nfc_id} nicht registriert."
            send_websocket_message("danger", message, nfc_id)
            return JsonResponse({"error": message, "message_type": "warning", "nfc_id": nfc_id}, status=200)

        # Toggle Check-in / Check-out
        if ada.is_checked_in:
            ada.is_checked_in = False
            ada.last_checkout_time = now()
            action = "Check-out"
            message_type = "info"
        else:
            ada.is_checked_in = True
            ada.last_checkin_time = now()
            action = "Check-in"
            message_type = "success"

        ada.save()

        # WebSocket-Benachrichtigung senden
        message = f"{ada.rank} {ada.last_name} {action}"
        send_websocket_message(message_type, message)

        return JsonResponse({"message": message, "message_type": message_type})

# Hilfsfunktion zur WebSocket-Benachrichtigung
def send_websocket_message(message_type, message, nfc_id=None):
    channel_layer = get_channel_layer()
    async_to_sync(channel_layer.group_send)(
        "checkin_checkout",
        {
            "type": "checkin_checkout_message",
            "message": message,
            "message_type": message_type,
            "nfc_id": nfc_id,
        },
    )

def all_users(request):
    users = AdA.objects.all().values(
        "id", "rank", "last_name", "first_name", "last_checkin_time", "last_checkout_time", "is_checked_in"
    )

    formatted_users = []
    for user in users:
        check_time = (
            localtime(user["last_checkin_time"]).strftime("%d.%m.%Y %H:%M") if user["is_checked_in"]
            else localtime(user["last_checkout_time"]).strftime("%d.%m.%Y %H:%M")
        ) if user["last_checkin_time"] or user["last_checkout_time"] else "-"

        formatted_users.append({
            "id": user["id"],
            "rank": user["rank"],
            "last_name": user["last_name"],
            "first_name": user["first_name"],
            "status": "Eingecheckt" if user["is_checked_in"] else "Ausgecheckt",
            "check_time": check_time,
        })

    return JsonResponse({"data": formatted_users}, safe=False)

@csrf_exempt
@require_POST
def manual_checkout(request, ada_id):
    ada = get_object_or_404(AdA, id=ada_id)

    if not ada.is_checked_in:
        return JsonResponse({"error": "AdA ist bereits ausgecheckt."}, status=400)

    ada.is_checked_in = False
    ada.last_checkout_time = now()
    ada.save()

    return JsonResponse({"message": f"{ada.rank} {ada.last_name} wurde ausgecheckt."}, status=200)

@csrf_exempt
def add_ada(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            new_ada = AdA.objects.create(
                rank=data["rank"],
                last_name=data["last_name"],
                first_name=data["first_name"]
            )
            return JsonResponse({"message": "AdA erfolgreich hinzugefügt!", "id": new_ada.id}, status=201)
        except Exception as e:
            return JsonResponse({"error": str(e)}, status=400)


@csrf_exempt
@require_POST
def register_nfc_card(request):
    data = json.loads(request.body)
    nfc_id = data.get("nfc_id")
    if not nfc_id:
        return JsonResponse({"error": "NFC-ID fehlt."}, status=400)

    try:
        ada = AdA.objects.get(id=data.get("ada_id"))
    except AdA.DoesNotExist:
        return JsonResponse({"error": "AdA nicht gefunden."}, status=400)

    if NFCChip.objects.filter(nfc_id=nfc_id, ada__isnull=False).exclude(ada=ada).exists():
        return JsonResponse({"error": "NFC-Karte ist bereits einem anderen AdA zugewiesen."}, status=400)

    # Eine bisherige (z.B. verlorene) Karte dieses AdA wird ersetzt
    with transaction.atomic():
        NFCChip.objects.filter(ada=ada).exclude(nfc_id=nfc_id).delete()
        NFCChip.objects.update_or_create(nfc_id=nfc_id, defaults={"ada": ada})

    return JsonResponse({"message": f"NFC-Karte {nfc_id} wurde {ada.rank} {ada.last_name} zugewiesen."}, status=201)

@csrf_exempt
def delete_ada(request, ada_id):
    if request.method == "DELETE":
        try:
            ada = AdA.objects.get(id=ada_id)
            ada.delete()
            return JsonResponse({"message": "AdA erfolgreich gelöscht!"}, status=200)
        except AdA.DoesNotExist:
            return JsonResponse({"error": "AdA nicht gefunden."}, status=404)
        except Exception as e:
            return JsonResponse({"error": str(e)}, status=400)

def get_ada_list(request):
    """API liefert alle AdAs; has_card zeigt, ob eine bisherige Karte ersetzt würde"""
    adas = AdA.objects.order_by("last_name", "first_name").values(
        "id", "rank", "last_name", "first_name", has_card=Q(nfc_chip__isnull=False)
    )
    return JsonResponse({"adas": list(adas)})

def battery_status(request):
    """Werte der USV; gelesen werden sie von core/ups.py, das als eigener Dienst läuft"""
    try:
        path = RUN / "ups.json"
        if time.time() - path.stat().st_mtime > 60:
            raise OSError("USV-Werte sind veraltet")
        data = json.loads(path.read_text())
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            data["cpu_temp_celsius"] = round(int(f.readline()) / 1000.0, 0)
        data["cpu_percent"] = psutil.cpu_percent()
        return JsonResponse(data)
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

@csrf_exempt
def import_excel(request):
    if request.method == "POST":
        try:
            uploaded_file = request.FILES.get("file")
            if not uploaded_file:
                return JsonResponse({"error": "Keine Datei hochgeladen."}, status=400)

            # Direkt lesen: das System auf den Geräten ist schreibgeschützt
            wb = openpyxl.load_workbook(uploaded_file)
            sheet = wb.active

            imported = 0
            header = [cell.value for cell in next(sheet.iter_rows(min_row=1, max_row=1))]
            for row in sheet.iter_rows(min_row=2, values_only=True):
                row_data = dict(zip(header, row))
                grad = row_data.get("Grad Kurzform")
                name = row_data.get("Name / Vorname")
                if grad and name:
                    last_name = name.split(",")[0] if "," in name else name
                    first_name = name.split(",")[1].strip() if "," in name else ""
                    # Überprüfen, ob AdA bereits existiert
                    if AdA.objects.filter(rank=grad.strip(), last_name=last_name.strip(), first_name=first_name.strip()).exists():
                        continue

                    AdA.objects.create(rank=grad.strip(), last_name=last_name.strip(), first_name=first_name.strip())
                    imported += 1
            if imported == 0:
                return JsonResponse({"message": "Keine neuen AdA importiert."}) 
            return JsonResponse({"message": f"{imported} AdA(s) erfolgreich importiert."})

        except Exception as e:
            return JsonResponse({"error": str(e)}, status=500)
