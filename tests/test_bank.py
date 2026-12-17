"""Prüft die Banklogik mit einer eigenen, vorübergehenden Datenbank pro Test.

Die simulierte Uhr erlaubt Sprünge über Wochen und Monatsgrenzen. Beträge in
Serverantworten stehen in Cent. Eingaben entsprechen dem Text aus dem Formular.
"""
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from mama_papa_bank import server as bank


class BankTest(unittest.TestCase):
    def setUp(self):
        """Startet jede Prüfung am selben Tag mit einem Elternzugang und einem Kinderkonto."""
        # Die Sitzungen und Fehlversuche liegen im Arbeitsspeicher. Eine eigene Datenbank
        # allein würde diese Werte zwischen den Tests nicht trennen.
        for cache in (bank.sessions, bank.failures):
            isolated = patch.dict(cache, clear=True)
            isolated.start()
            self.addCleanup(isolated.stop)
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
        """Ruft die gleiche Banklogik wie der HTTP-Handler auf. Ohne token handeln die Eltern."""
        with bank.transaction() as db:
            return bank.api(db, action, data, self.parent if token is None else token)

    def test_schedule(self):
        """Prüft Nachzahlungen, Zinsen vor Taschengeld und das Abschalten beider Regeln."""
        self.call("Aufladen", amount="98,00", balance=0, subject="", id=1)
        self.call("settings", weekly="2", weekday=6, rate="12", id=1)
        self.clock.return_value = date(2026, 2, 1)
        for _ in range(2):
            rows = self.call("view")["entries"]
            # Vom 24. Januar bis zum 1. Februar fallen zwei Sonntage an. Auf 98 € folgen
            # 2 € Taschengeld, 1 € Zinsen und wieder 2 €. Die neueste Zeile steht vorne.
            self.assertEqual([r["balance"] for r in rows], [10300, 10100, 10000, 9800])
            self.assertEqual(rows[1]["kind"], "Zinsen")
        self.call("settings", weekly="0", weekday=6, rate="0", id=1)
        self.clock.return_value = date(2026, 4, 1)
        self.assertEqual(len(self.call("view")["entries"]), 4)

    def test_permissions(self):
        """Ein Kind darf nur sein Konto sehen. Nach dem Abmelden verliert der Schlüssel seine Wirkung."""
        self.call("create", name="Zwei", pin="3333", avatar=2)
        token = self.call("login", id=1, pin="0123")["token"]
        self.assertEqual(len(self.call("view", token, id=1)["accounts"]), 1)
        for action, owner in [("view", 2), ("Aufladen", 1), ("settings", 1)]:
            with self.assertRaises(PermissionError):
                self.call(action, token, id=owner)
        self.call("logout", token)
        with self.assertRaises(PermissionError):
            self.call("view", token, id=1)

    def test_session_expires_even_with_regular_views(self):
        """Auch ein Abruf kurz vor Ablauf verlängert die 15 Minuten nicht."""
        with patch.object(bank.time, "monotonic", return_value=100) as clock:
            token = self.call("login", id=1, pin="0123")["token"]
            clock.return_value = 999
            self.call("view", token, id=1)
            clock.return_value = 1000
            with self.assertRaises(PermissionError):
                self.call("view", token, id=1)

    def test_pin_change_ends_child_session(self):
        """Eine neue Kinder-PIN macht die alte PIN und die laufende Kindersitzung ungültig."""
        token = self.call("login", id=1, pin="0123")["token"]
        self.call("settings", id=1, pin="4321", weekly="0", weekday=6, rate="0")
        with self.assertRaises(PermissionError):
            self.call("view", token, id=1)
        with self.assertRaises(ValueError):
            self.call("login", id=1, pin="0123")
        self.call("login", id=1, pin="4321")

    def test_balance(self):
        """Prüft Zahlformate, Überziehung und einen zweiten Abbuchungsversuch mit veraltetem Stand."""
        self.call("Aufladen", id=1, balance=0, amount="10.50", subject="Test")
        for value in ("10,51", "0", "1.123", "-5"):
            with self.assertRaises(ValueError):
                self.call("Abheben", id=1, balance=1050, amount=value, subject="Eis")
        self.call("Abheben", id=1, balance=1050, amount="1,5", subject="Eis")
        with self.assertRaises(ValueError):
            self.call("Abheben", id=1, balance=1050, amount="1,5", subject="Eis")
        self.assertEqual(self.call("view")["accounts"][0]["balance"], 900)

    def test_backup_restore(self):
        """Prüft Zugriff, gesicherte Einstellungen und nach dem Import fälliges Taschengeld."""
        self.assertEqual(self.call("start")["children"][0]["show_pin"], 1)
        self.call("settings", id=1, weekly="2", weekday=6, rate="6", show_pin=False)
        self.call("Aufladen", id=1, balance=0, amount="10,50", subject="Geschenk")
        self.call("create", name="Zwei", pin="3333", avatar=2)
        token = self.call("login", id=1, pin="0123")["token"]
        for action in ("backup", "restore"):
            with self.assertRaises(PermissionError):
                self.call(action, token)
        saved = self.call("backup")
        self.assertEqual([a["id"] for a in saved["payload"]["accounts"]], [1, 2])
        self.call("Abheben", id=1, balance=1050, amount="1", subject="Eis")
        self.clock.return_value = date(2026, 1, 25)
        restored = self.call("restore", **saved)
        self.assertEqual(restored["accounts"][0]["balance"], 1250)
        self.assertEqual(restored["entries"][1]["subject"], "Geschenk")
        self.assertEqual(self.call("start")["children"][0]["show_pin"], 0)
        with self.assertRaises(PermissionError):
            self.call("view", token, id=1)
        self.call("login", id=1, pin="0123")

    def test_broken_backup_rolls_back(self):
        """Eine falsche Buchung muss selbst bei neu berechneter Prüfsumme den Import stoppen."""
        self.call("Aufladen", id=1, balance=0, amount="5", subject="")
        saved = self.call("backup")
        saved["payload"]["entries"][0]["balance"] = 0
        with self.assertRaises(ValueError):
            self.call("restore", **saved)
        saved["checksum"] = bank.checksum(saved["payload"])
        with self.assertRaises(ValueError):
            self.call("restore", **saved)
        self.assertEqual(self.call("view")["entries"][0]["balance"], 500)

    def test_statement(self):
        """Prüft das Geldformat sowie PDF-Auszüge für eine leere und eine mehrseitige Liste."""
        from mama_papa_bank.statement import euros, statement
        self.assertEqual(euros(-21400), "−214 €")
        self.assertEqual(euros(150), "1,50 €")
        self.assertTrue(statement(self.call("view")).startswith(b"%PDF-"))
        for i in range(25):
            self.call("Aufladen", id=1, balance=i*100, amount="1", subject="Geburtstagsgeld")
        pdf = statement(self.call("view"))
        self.assertGreaterEqual(pdf.count(b"/Type /Page\n"), 2)

    def test_child_withdrawal(self):
        """Die Anfrage allein ändert den Stand nicht. Nur die erste gültige Freigabe bucht Geld ab."""
        self.call("Aufladen", id=1, amount="10", balance=0, subject="")
        child = self.call("login", id=1, pin="0123")["token"]
        data = dict(id=1, amount="4,50", balance=1000, subject="Buch")
        for pin in ("", "1111"):
            with self.assertRaises(ValueError):
                self.call("withdraw", child, **data, pin=pin)
        self.assertEqual(self.call("view")["withdrawals"], [])
        pending = self.call("withdraw", child, **data, pin="0123")
        self.assertEqual(pending["accounts"][0]["balance"], 1000)
        self.assertEqual(len(pending["entries"]), 1)
        key = pending["withdrawals"][0]["id"]
        for action in ("approve", "reject", "Abheben"):
            with self.assertRaises(PermissionError):
                self.call(action, child, withdrawal=key, **data)
        self.call("create", name="Zwei", pin="3333", avatar=2)
        other = self.call("login", id=2, pin="3333")["token"]
        self.assertEqual(self.call("view", other, id=2)["withdrawals"], [])
        with self.assertRaises(PermissionError):
            self.call("withdraw", other, **data, pin="0123")
        with self.assertRaises(ValueError):
            self.call("approve", id=2, withdrawal=key)
        result = self.call("approve", id=1, withdrawal=key)
        self.assertEqual(result["entries"][0]["amount"], -450)
        self.assertEqual(result["entries"][0]["subject"], "Buch")
        with self.assertRaises(ValueError):
            self.call("approve", id=1, withdrawal=key)
        self.assertEqual(self.call("view")["accounts"][0]["balance"], 550)

    def test_decline_and_recheck_balance(self):
        """Nach einer weiteren Ausgabe reicht das Geld nicht mehr. Die Ablehnung bleibt für das Kind sichtbar."""
        self.call("Aufladen", id=1, amount="10", balance=0, subject="")
        child = self.call("login", id=1, pin="0123")["token"]
        with self.assertRaises(ValueError):
            self.call("withdraw", child, id=1, amount="11", balance=1000, subject="Eis", pin="0123")
        self.call("withdraw", child, id=1, amount="8", balance=1000, subject="Eis", pin="0123")
        saved = self.call("backup")
        key = self.call("restore", **saved)["withdrawals"][0]["id"]
        self.call("Abheben", id=1, amount="5", balance=1000, subject="Eis")
        with self.assertRaises(ValueError):
            self.call("approve", id=1, withdrawal=key)
        result = self.call("reject", id=1, withdrawal=key)
        self.assertEqual(result["withdrawals"], [])
        self.assertEqual(result["accounts"][0]["balance"], 500)
        child = self.call("login", id=1, pin="0123")["token"]
        self.assertTrue(self.call("view", child, id=1)["withdrawals"][0]["rejected"])
        self.assertEqual(self.call("dismiss", child, id=1, withdrawal=key)["withdrawals"], [])

    def test_withdrawals_require_reason(self):
        """Ein leerer Grund oder nur Leerzeichen reichen weder bei Eltern noch bei Kindern aus."""
        self.call("Aufladen", id=1, amount="10", balance=0, subject="")
        child = self.call("login", id=1, pin="0123")["token"]
        for reason in ("", "   "):
            for action, token in (("Abheben", self.parent), ("withdraw", child)):
                with self.assertRaisesRegex(ValueError, "Grund"):
                    self.call(action, token, id=1, amount="5", balance=1000,
                              subject=reason, pin="0123" if token == child else "")
        result = self.call("view")
        self.assertEqual(result["withdrawals"], [])
        self.assertEqual(result["accounts"][0]["balance"], 1000)

    def test_balance_notices_are_separate_and_once_only(self):
        """Eltern und Kind holen Änderungen getrennt ab. Alte Antworten dürfen neue Hinweise nicht löschen."""
        token = self.call("login", id=1, pin="0123")["token"]
        self.assertIsNone(self.call("view")["change"])
        entry = self.call("Aufladen", amount="100", id=1, balance=0, subject="")["change"]
        self.assertEqual(entry["previous"], 0)
        entry = entry["entry"]
        self.assertTrue(self.call("claim_change", id=1, entry=entry)["claimed"])
        self.assertFalse(self.call("claim_change", id=1, entry=entry)["claimed"])
        debit = self.call("Abheben", id=1, balance=10000, amount="1", subject="Eis")["change"]
        self.assertEqual(debit["previous"], 10000)
        child = self.call("view", token, id=1)["change"]
        self.assertEqual(child, {"previous": 0, "entry": debit["entry"]})
        with self.assertRaises(PermissionError):
            self.call("claim_change", token, id=2, entry=entry)
        self.assertFalse(self.call("claim_change", token, id=1, entry=entry)["claimed"])
        self.assertTrue(self.call("claim_change", token, id=1, entry=child["entry"])["claimed"])
        self.assertIsNone(self.call("view", token, id=1)["change"])
        self.assertIsNone(self.call("restore", **self.call("backup"))["change"])

    def test_scheduled_balance_notices(self):
        """Auch automatische Zahlungen lösen eine Anzeige aus. Die jüngste Buchung bestimmt die Nummer."""
        self.call("settings", weekly="10", weekday=6, rate="12", id=1)
        self.clock.return_value = date(2026, 1, 25)
        pocket = self.call("view")
        self.assertEqual(pocket["change"]["entry"], pocket["entries"][0]["id"])
        self.call("settings", weekly="0", weekday=6, rate="12", id=1)
        self.clock.return_value = date(2026, 2, 1)
        interest = self.call("view")
        self.assertEqual(interest["entries"][0]["kind"], "Zinsen")
        self.assertEqual(interest["change"]["entry"], interest["entries"][0]["id"])
        self.assertFalse(self.call("claim_change", id=1, entry=pocket["change"]["entry"])["claimed"])
        self.assertTrue(self.call("claim_change", id=1, entry=interest["change"]["entry"])["claimed"])

    def test_delete_child(self):
        """Nur bestätigtes Löschen entfernt das Kind samt Anfragen und Buchungen. Andere Konten bleiben bestehen."""
        self.call("create", name="Zwei", pin="3333", avatar=2)
        token = self.call("login", id=2, pin="3333")["token"]
        self.call("Aufladen", id=2, balance=0, amount="10", subject="")
        self.call("withdraw", token, id=2, balance=1000, amount="1", subject="Eis", pin="3333")
        args = dict(id=2, name="Zwei", balance=1000, pin="000012")
        with self.assertRaises(PermissionError):
            self.call("delete", token, **args)
        for change in ({"pin": "2222"}, {"balance": 0}, {"id": 0}, {"name": "Test"}):
            with self.assertRaises(ValueError):
                self.call("delete", **(args | change))
        result = self.call("delete", **args)
        self.assertEqual([a["name"] for a in result["accounts"]], ["Test"])
        self.assertEqual(result["id"], 1)
        with self.assertRaises(PermissionError):
            self.call("view", token, id=2)
        saved = self.call("backup")["payload"]
        self.assertEqual(saved["withdrawals"], [])
        self.assertEqual(saved["entries"], [])
        with bank.transaction() as db:
            self.assertFalse(db.execute("SELECT 1 FROM balance_notices WHERE owner=2").fetchone())
        empty = self.call("delete", id=1, name="Test", balance=0, pin="000012")
        self.assertEqual(empty["accounts"], [])
        self.assertEqual(empty["id"], 0)
        self.assertGreater(self.call("create", name="Neu", pin="1111", avatar=1)["id"], 2)

    def test_parent_recovery(self):
        """Nur der jüngste Code gilt und nur einmal. Die neue Eltern-PIN lässt Kinderkonten unberührt."""
        child = self.call("login", id=1, pin="0123")["token"]
        with self.assertRaises(PermissionError):
            self.call("recovery_code", child, id=1, pin="0123")
        with self.assertRaises(ValueError):
            self.call("recovery_code", pin="1111")
        old = self.call("recovery_code", pin="000012")["code"]
        code = self.call("recovery_code", pin="000012")["code"]
        self.assertNotIn(code, str(self.call("backup")))
        with self.assertRaises(ValueError):
            self.call("recover", "", code=old, pin="4444")
        self.call("recover", "", code=code, pin="4444")
        with self.assertRaises(ValueError):
            self.call("recover", "", code=code, pin="5555")
        with self.assertRaises(PermissionError):
            self.call("view")
        with self.assertRaises(ValueError):
            self.call("login", "", pin="000012")
        fresh = self.call("login", "", pin="4444")["token"]
        self.assertEqual(self.call("view", fresh)["accounts"][0]["name"], "Test")
        self.call("view", child, id=1)

    def test_existing_unseen_credit_after_update(self):
        """Stellt die alte Tabelle nach und prüft, dass zwei App-Starts keine Buchungen verdoppeln."""
        self.call("Aufladen", id=1, amount="10", balance=0, subject="")
        self.call("Aufladen", id=1, amount="2", balance=1000, subject="")
        with bank.transaction() as db:
            db.execute("DROP TABLE balance_notices")
            db.execute("CREATE TABLE credit_notices(owner INTEGER, viewer INTEGER, entry INTEGER)")
            db.execute("INSERT INTO credit_notices VALUES(1, 0, 2)")
        bank.init()
        bank.init()
        result = self.call("view")
        self.assertEqual(result["change"], {"entry": 2, "previous": 1000})
        self.assertEqual(result["accounts"][0]["balance"], 1200)
        self.assertEqual(len(result["entries"]), 2)

    def test_parent_pin_approves_only_one_request_in_child_session(self):
        """Die Eltern-PIN bestätigt eine einzelne Auszahlung und verleiht dem Kind keine Elternrechte."""
        self.call("create", name="Zwei", pin="3333", avatar=2)
        child = self.call("login", id=1, pin="0123")["token"]
        self.call("Aufladen", id=1, amount="10", balance=0, subject="")
        for reason in ("Kino", "Buch"):
            pending = self.call("withdraw", child, id=1, amount="3", balance=1000,
                                subject=reason, pin="0123")
        key = pending["withdrawals"][0]["id"]
        for pin in ("", "0123"):
            with self.assertRaises(ValueError):
                self.call("approve_here", child, id=1, withdrawal=key, pin=pin)
        with self.assertRaises(PermissionError):
            self.call("approve_here", child, id=2, withdrawal=key, pin="000012")
        self.assertEqual(len(self.call("view", child, id=1)["withdrawals"]), 2)
        result = self.call("approve_here", child, id=1, withdrawal=key, pin="000012")
        self.assertFalse(result["parent"])
        self.assertEqual(len(result["accounts"]), 1)
        self.assertEqual(result["accounts"][0]["balance"], 700)
        self.assertEqual(result["entries"][0]["subject"], "Kino")
        self.assertEqual([w["subject"] for w in result["withdrawals"]], ["Buch"])
        with self.assertRaises(PermissionError):
            self.call("backup", child)
        with self.assertRaises(ValueError):
            self.call("approve", id=1, withdrawal=key)
        self.assertEqual(self.call("view", id=1)["accounts"][0]["balance"], 700)

    def test_child_cancels_only_own_pending_withdrawal(self):
        """Prüft beide Reihenfolgen, wenn Eltern freigeben und das Kind die Anfrage zurückzieht."""
        self.call("create", name="Zwei", pin="3333", avatar=2)
        child = self.call("login", id=1, pin="0123")["token"]
        other = self.call("login", id=2, pin="3333")["token"]
        self.call("Aufladen", id=1, amount="10", balance=0, subject="")
        for reason in ("Kino", "Buch"):
            pending = self.call("withdraw", child, id=1, amount="3", balance=1000,
                                subject=reason, pin="0123")
        first, second = [w["id"] for w in pending["withdrawals"]]
        for token in (other, self.parent):
            with self.assertRaises(PermissionError):
                self.call("cancel_withdrawal", token, id=1, withdrawal=first)
        with self.assertRaises(ValueError):
            self.call("cancel_withdrawal", other, id=2, withdrawal=first)
        result = self.call("cancel_withdrawal", child, id=1, withdrawal=first)
        self.assertEqual(result["entries"], pending["entries"])
        self.assertEqual(result["accounts"][0]["balance"], 1000)
        self.assertEqual([w["id"] for w in self.call("view")["withdrawals"]], [second])
        with self.assertRaises(ValueError):
            self.call("approve", id=1, withdrawal=first)
        self.call("approve", id=1, withdrawal=second)
        with self.assertRaises(ValueError):
            self.call("cancel_withdrawal", child, id=1, withdrawal=second)
        self.assertEqual(self.call("view", id=1)["accounts"][0]["balance"], 700)

    def test_release_version(self):
        """Weboberfläche, Docker und Versionsverlauf müssen zur Home-Assistant-Version passen."""
        root = bank.WEB.parent
        self.assertEqual(self.call("start", "")["version"], bank.VERSION)
        self.assertIn(f"ARG BUILD_VERSION={bank.VERSION}", (root / "Dockerfile").read_text().splitlines())
        self.assertEqual((root / "CHANGELOG.md").read_text().splitlines()[0], f"# {bank.VERSION}")
