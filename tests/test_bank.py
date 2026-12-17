import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from mama_papa_bank import server as bank


class BankTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = patch.object(bank, "DB", Path(tmp.name) / "test.sqlite")
        db.start()
        self.addCleanup(db.stop)
        clock = patch.object(bank, "today", return_value=date(2026, 1, 24))
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        bank.init()
        self.parent = self.call("setup", "", pin="000012")["token"]
        self.call("create", name="Test", avatar=1, pin="0123")

    def call(self, action, token=None, **data):
        with bank.transaction() as db:
            return bank.api(db, action, data, self.parent if token is None else token)

    def test_schedule(self):
        self.call("Aufladen", amount="98,00", balance=0, subject="", id=1)
        self.call("settings", weekly="2", weekday=6, rate="12", id=1)
        self.clock.return_value = date(2026, 2, 1)
        for _ in range(2):
            rows = self.call("view")["entries"]
            self.assertEqual([r["balance"] for r in rows], [10300, 10100, 10000, 9800])
            self.assertEqual(rows[1]["kind"], "Zinsen")
        self.call("settings", weekly="0", weekday=6, rate="0", id=1)
        self.clock.return_value = date(2026, 4, 1)
        self.assertEqual(len(self.call("view")["entries"]), 4)

    def test_permissions(self):
        self.call("create", name="Zwei", pin="3333", avatar=2)
        token = self.call("login", id=1, pin="0123")["token"]
        self.assertEqual(len(self.call("view", token, id=1)["accounts"]), 1)
        for action, owner in [("view", 2), ("Aufladen", 1), ("settings", 1)]:
            with self.assertRaises(PermissionError):
                self.call(action, token, id=owner)
        self.call("logout", token)
        with self.assertRaises(PermissionError):
            self.call("view", token, id=1)

    def test_balance(self):
        self.call("Aufladen", id=1, balance=0, amount="10.50", subject="Test")
        for value in ("10,51", "0", "1.123", "-5"):
            with self.assertRaises(ValueError):
                self.call("Abheben", id=1, balance=1050, amount=value, subject="")
        self.call("Abheben", id=1, balance=1050, amount="1,5", subject="Eis")
        with self.assertRaises(ValueError):
            self.call("Abheben", id=1, balance=1050, amount="1,5", subject="Eis")
        self.assertEqual(self.call("view")["accounts"][0]["balance"], 900)
