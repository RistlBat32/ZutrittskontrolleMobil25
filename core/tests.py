import importlib
import itertools
import sys
from pathlib import Path
from unittest import TestCase, mock


class NewCardsTests(TestCase):
    def test_card_counts_once_until_removed(self):
        stubs = {m: mock.MagicMock(__all__=[]) for m in ("RPi", "RPi.GPIO", "pn532", "LEDControl", "buzzer")}
        with mock.patch.dict(sys.modules, stubs), mock.patch.object(sys, "path", [str(Path(__file__).parent), *sys.path]):
            new_cards = importlib.import_module("nfc_service").new_cards
        # held, one missed read, still held | removed, back | other card directly after
        reads = iter(["A", "A", None, "A", None, None, None, "A", "B"])
        self.assertEqual(list(itertools.islice(new_cards(lambda: next(reads)), 3)), ["A", "A", "B"])
