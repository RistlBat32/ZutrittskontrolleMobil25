import io
import json
import socket
import tempfile
import threading
from pathlib import Path
from unittest import mock

import openpyxl
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from core.models import AdA, NFCChip


class ApiTests(TestCase):
    def setUp(self):
        self.ada = AdA.objects.create(rank="Sdt", last_name="Muster", first_name="Max")

    def post(self, path, **data):
        return self.client.post(f"/api/{path}/", data, content_type="application/json")

    def upload(self, content):
        with self.settings(MEDIA_ROOT="/proc/not-writable"):  # as on the devices
            return self.client.post("/api/import_excel/", {"file": SimpleUploadedFile("a.xlsx", content)})

    def test_scan_toggles_and_get_is_rejected(self):
        NFCChip.objects.create(nfc_id="AA", ada=self.ada)
        self.assertEqual(self.post("checkin", nfc_id="AA").json()["message_type"], "success")
        self.assertEqual(self.client.get(f"/api/checkout/{self.ada.id}/").status_code, 405)
        self.assertEqual(self.post("checkin", nfc_id="AA").json()["message_type"], "info")
        self.assertEqual(self.client.get("/api/checkin/").status_code, 405)

    def test_new_card_replaces_lost_card(self):
        for nfc_id in ("OLD", "NEW", "NEW"):
            self.assertEqual(self.post("register_nfc_card", nfc_id=nfc_id, ada_id=self.ada.id).status_code, 201)
        self.assertEqual(list(NFCChip.objects.values_list("nfc_id", "ada")), [("NEW", self.ada.id)])
        self.assertTrue(self.client.get("/api/get_ada_list/").json()["adas"][0]["has_card"])

    def test_unassigned_card_can_be_registered(self):
        NFCChip.objects.create(nfc_id="FREE")
        self.assertEqual(self.post("register_nfc_card", nfc_id="FREE", ada_id=self.ada.id).status_code, 201)

    def test_card_of_someone_else_is_refused_and_nothing_is_lost(self):
        other = AdA.objects.create(rank="Kpl", last_name="Other", first_name="Ona")
        NFCChip.objects.create(nfc_id="A", ada=self.ada)
        NFCChip.objects.create(nfc_id="B", ada=other)
        self.assertEqual(self.post("register_nfc_card", nfc_id="B", ada_id=self.ada.id).status_code, 400)
        self.assertEqual(NFCChip.objects.count(), 2)

    def test_import_keeps_people_with_same_surname_and_skips_known(self):
        wb = openpyxl.Workbook()
        for row in (["Grad Kurzform", "Name / Vorname"], ["Sdt", "Muster, Max"], ["Sdt", "Muster, Peter"]):
            wb.active.append(row)
        buf = io.BytesIO()
        wb.save(buf)
        self.assertEqual(self.upload(buf.getvalue()).status_code, 200)
        self.assertEqual(sorted(AdA.objects.values_list("first_name", flat=True)), ["Max", "Peter"])

    def test_broken_import_reports_error(self):
        response = self.upload(b"junk")
        self.assertEqual(response.status_code, 500)
        self.assertIn("error", response.json())

    def test_update_needs_post_and_reports_idle_without_updater(self):
        self.assertEqual(self.client.get("/api/update/").json(), {"state": "idle"})
        self.assertEqual(self.client.get("/api/update/confirm/").status_code, 405)

    def test_wipe_passes_the_pin_on_and_reports_refusal(self):
        with tempfile.TemporaryDirectory() as d, mock.patch("api.update.RUN", Path(d)), socket.socket(socket.AF_UNIX) as s:
            self.assertEqual(self.post("wipe", pin="123456").status_code, 503)
            s.bind(f"{d}/wipe.sock")
            s.listen()

            def helper():
                for answer in ("Falscher PIN.", "ok"):
                    conn, _ = s.accept()
                    with conn:
                        self.pins.append(conn.recv(100))
                        conn.sendall(answer.encode())

            self.pins = []
            threading.Thread(target=helper, daemon=True).start()
            self.assertEqual(self.post("wipe", pin="000000").status_code, 403)
            self.assertEqual(self.post("wipe", pin="123456").status_code, 200)
            self.assertEqual(self.pins, [b"000000", b"123456"])
            self.assertEqual(self.client.get("/api/wipe/").status_code, 405)

    def test_dashboard_shows_the_serial_number(self):
        with mock.patch("socket.gethostname", return_value="ZuKoMob253"):
            self.assertContains(self.client.get("/web/"), "Seriennummer 3 &middot; ZuKoMob253")
        with mock.patch("socket.gethostname", return_value="laptop"):
            self.assertNotContains(self.client.get("/web/"), "Seriennummer")

    def test_preferences_are_kept_and_mute_the_buzzer(self):
        with tempfile.TemporaryDirectory() as d, self.settings(DATA_DIR=Path(d)), \
                mock.patch.dict("os.environ", ZUKO_DATA_DIR=d), \
                mock.patch.dict("sys.modules", {"RPi": mock.MagicMock(), "RPi.GPIO": mock.MagicMock()}):
            from core import buzzer
            self.assertTrue(buzzer.enabled())
            self.assertContains(self.client.get("/web/"), 'data-bs-theme="light"')
            self.assertEqual(self.post("preferences", buzzer=False).json(), {"dark": False, "buzzer": False})
            self.assertEqual(self.post("preferences", dark=True).json(), {"dark": True, "buzzer": False})
            self.assertFalse(buzzer.enabled())
            self.assertContains(self.client.get("/web/"), '<html lang="de" data-bs-theme="dark">')
            for bad in ({"dark": "no"}, {"other": True}):
                self.assertEqual(self.post("preferences", **bad).status_code, 400)
            (Path(d) / "preferences.json").write_text("broken")
            self.assertTrue(buzzer.enabled())
            self.assertEqual(self.client.get("/web/").status_code, 200)

    def test_ups_values_and_shutdown_go_through_files(self):
        from core import ups
        registers = {0x02: [0x40], 0x10: [0x9F, 0x4B, 0xDC, 5, 0xCA, 0x71], 0x20: [0xFD, 0x40, 0xFF, 0xFF, 86, 0]}
        bus = mock.Mock(read_i2c_block_data=lambda address, register, length: registers[register][:length])
        values = ups.read(bus)
        self.assertEqual((values["charging_state"], values["voltage_mV"], values["battery_current"], values["battery_percent"]),
                         ("fast_charging", 19359, -1, 86))
        with tempfile.TemporaryDirectory() as d, mock.patch("api.views.RUN", Path(d)), \
                mock.patch("ZutrittskontrolleMobil25.views.RUN", Path(d)):
            self.assertEqual(self.client.get("/api/battery/").status_code, 500)
            (Path(d) / "ups.json").write_text(json.dumps(values))
            with mock.patch("api.views.psutil", mock.Mock(cpu_percent=lambda: 1.0)), \
                    mock.patch("api.views.open", mock.mock_open(read_data="44000\n"), create=True):
                self.assertEqual(self.client.get("/api/battery/").json()["battery_percent"], 86)
            self.assertEqual(self.client.post("/shutdown/").status_code, 503)
            (Path(d) / "request").mkdir()
            self.assertEqual(self.client.get("/shutdown/").status_code, 405)
            self.assertEqual(self.client.post("/shutdown/").status_code, 200)
            self.assertTrue((Path(d) / "request/shutdown").exists())
