"""MamaPapaBank verwaltet virtuelle Taschengeldkonten in SQLite.

Der HTTP-Handler liest die Anfrage. api() prüft die Berechtigung und führt die
Aktion aus. Alle Änderungen am Guthaben laufen über book(), auch beim Import.
Ein Betrag von 125 steht für 1,25 €. Ein Zinssatz von 125 bedeutet 1,25 % pro Jahr."""
import hashlib
import json
import logging
import mimetypes
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

# Die Tests importieren das Paket. Docker startet server.py direkt.
if __package__:
    from .statement import statement
else:
    from statement import statement

ZONE = ZoneInfo("Europe/Berlin")
DB = Path(os.getenv("DATA_DIR", "/data")) / "bank.sqlite3"
WEB = Path(__file__).parent / "web"
# App und Home Assistant lesen dieselbe Versionsnummer.
VERSION = json.loads((WEB.parent / "config.json").read_text(encoding="utf-8"))["version"]
MAX_BACKUP = 16 * 1024 * 1024
# Diese Daten leben nur bis zum nächsten Serverstart. Ein Sitzungsschlüssel verweist
# auf die Kontonummer und den Ablaufzeitpunkt. failures sammelt die Zeiten falscher PINs.
sessions = {}
failures = {}


@contextmanager
def transaction():
    """Fasst alle Datenbankänderungen einer Aktion zusammen. Bei Fehlern verwirft SQLite sie."""
    with closing(sqlite3.connect(DB, timeout=15)) as db, db:
        db.row_factory = sqlite3.Row
        # Die Schreibsperre greift schon vor dem Lesen. So können zwei Geräte
        # dieselbe Anfrage nicht gleichzeitig freigeben oder zurückziehen.
        db.execute("BEGIN IMMEDIATE")
        yield db


def init():
    """Legt fehlende Tabellen an und übernimmt die Daten älterer Versionen."""
    DB.parent.mkdir(parents=True, exist_ok=True)
    with transaction() as db:
        # Konto 0 steht für die Eltern. Kinder haben positive Nummern.
        # entries enthält gebuchte Beträge, withdrawals offene oder abgelehnte Anfragen.
        # balance_notices merkt sich den Ausgangswert der nächsten Animation pro Ansicht.
        db.executescript("""
        CREATE TABLE IF NOT EXISTS accounts(
            id INTEGER PRIMARY KEY, name TEXT UNIQUE, avatar INTEGER, pin TEXT,
            weekly INTEGER DEFAULT 0, weekday INTEGER DEFAULT 6,
            rate INTEGER DEFAULT 0, processed TEXT);
        CREATE TABLE IF NOT EXISTS bank_settings(
            id INTEGER PRIMARY KEY CHECK(id=1), recovery_hash BLOB, last_child INTEGER DEFAULT 0);
        INSERT OR IGNORE INTO bank_settings(id) VALUES(1);
        CREATE TABLE IF NOT EXISTS entries(
            id INTEGER PRIMARY KEY, owner INTEGER, day TEXT, kind TEXT,
            subject TEXT, amount INTEGER, balance INTEGER CHECK(balance >= 0));
        CREATE TABLE IF NOT EXISTS withdrawals(
            id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER NOT NULL,
            day TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount > 0),
            subject TEXT NOT NULL, rejected INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS balance_notices(
            owner INTEGER NOT NULL, viewer INTEGER NOT NULL, entry INTEGER NOT NULL,
            previous INTEGER NOT NULL,
            PRIMARY KEY(owner, viewer));
        CREATE INDEX IF NOT EXISTS history ON entries(owner, id);
        """)
        # Frühere Versionen merkten nur Gutschriften vor. Der alte Stand ergibt sich
        # aus dem Stand nach der Buchung abzüglich des gebuchten Betrags.
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='credit_notices'").fetchone():
            db.execute("""INSERT OR IGNORE INTO balance_notices(owner,viewer,entry,previous)
                          SELECT c.owner,c.viewer,c.entry,e.balance-e.amount
                          FROM credit_notices c JOIN entries e ON e.id=c.entry""")
            db.execute("DROP TABLE credit_notices")
        if "show_pin" not in {r["name"] for r in db.execute("PRAGMA table_info(accounts)")}:
            db.execute("ALTER TABLE accounts ADD COLUMN show_pin INTEGER DEFAULT 1")


def balance(db, owner):
    """Liest den Stand der letzten Buchung. Ein neues Konto beginnt bei null."""
    row = db.execute("SELECT balance FROM entries WHERE owner=? ORDER BY id DESC LIMIT 1",
                     (owner,)).fetchone()
    return row[0] if row else 0


def book(db, owner, day, kind, amount, subject="", *, importing=False):
    """Speichert die Änderung und den neuen Stand. Ausgaben haben ein negatives Vorzeichen."""
    total = balance(db, owner) + amount
    if total < 0:
        raise ValueError("Das Guthaben reicht nicht aus.")
    entry = db.execute("INSERT INTO entries(owner,day,kind,subject,amount,balance) VALUES(?,?,?,?,?,?)",
                       (owner, day.isoformat(), kind, subject, amount, total)).lastrowid
    if not importing:
        # Eltern und Kind sehen die Animation unabhängig voneinander. Bei weiteren
        # Buchungen bleibt der Ausgangswert erhalten. Nur die letzte Buchungs-ID wechselt.
        db.executemany("""INSERT INTO balance_notices(owner,viewer,entry,previous) VALUES(?,?,?,?)
                          ON CONFLICT(owner,viewer) DO UPDATE SET entry=excluded.entry""",
                       [(owner, viewer, entry, total - amount) for viewer in (0, owner)])


def settle(db, today):
    """Holt fällige Zinsen und Taschengeld bis einschließlich heute in Tagesreihenfolge nach."""
    for a in db.execute("SELECT * FROM accounts WHERE id>0 AND processed<?", (today.isoformat(),)):
        # processed ist der letzte vollständig abgerechnete Tag. Der nächste Durchlauf
        # beginnt am Folgetag, auch wenn die App mehrere Wochen ausgeschaltet war.
        day = date.fromisoformat(a["processed"])
        while day < today:
            day += timedelta(days=1)
            if day.day == 1 and a["rate"]:
                # Erst den Vormonat verzinsen, dann das heutige Taschengeld buchen.
                # 10 000 Basispunkte ergeben 100 %. Für einen Monat teilen wir zusätzlich
                # durch 12. Der halbe Divisor (60 000) rundet ab einem halben Cent auf.
                interest = (balance(db, a["id"]) * a["rate"] + 60000) // 120000
                if interest:
                    book(db, a["id"], day, "Zinsen", interest)
            if a["weekly"] and day.weekday() == a["weekday"]:
                book(db, a["id"], day, "Taschengeld", a["weekly"])
        db.execute("UPDATE accounts SET processed=? WHERE id=?", (day.isoformat(), a["id"]))


def today():
    """Bestimmt den Buchungstag nach Berliner Ortszeit, auch wenn der Server in UTC läuft."""
    return datetime.now(ZONE).date()


def scheduler():
    """Prüft auch bei geschlossenem Browser alle 30 Sekunden, ob Zahlungen fällig sind."""
    while True:
        try:
            with transaction() as db:
                settle(db, today())
        except Exception:
            logging.exception("Automatische Buchung fehlgeschlagen")
        time.sleep(30)


def pin_hash(pin, salt=None):
    """Erzeugt einen Prüfwert für die PIN und speichert den zufälligen Zusatz davor."""
    # Beim Anlegen bekommt jede PIN einen eigenen Zufallswert (Salt). Beim Prüfen
    # brauchen wir denselben Wert, damit sich das Ergebnis vergleichen lässt.
    salt = salt or secrets.token_hex(16)
    return salt + ":" + hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 600000).hex()


def check(condition, message="Bitte prüfe deine Eingaben."):
    """Bricht eine ungültige Aktion ab. Der HTTP-Handler gibt die Meldung an das Formular weiter."""
    if not condition:
        raise ValueError(message)


def number(value):
    """Wandelt zum Beispiel „2,5“ oder „2.50“ ohne Gleitkommarechnung in 250 um."""
    check(type(value) is str and re.fullmatch(r"[0-9]{1,6}([.,][0-9]{1,2})?", value),
          "Bitte einen Betrag mit höchstens zwei Nachkommastellen eingeben.")
    whole, _, digits = value.replace(",", ".").partition(".")
    return int(whole) * 100 + int(digits.ljust(2, "0"))


def checksum(payload):
    """Berechnet die Prüfsumme unabhängig von der Reihenfolge der JSON-Felder."""
    # Die Prüfsumme erkennt beschädigte Daten. Wer die Datei bearbeitet, kann sie
    # neu berechnen. Deshalb prüft restore() auch den Inhalt.
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def backup(db):
    """Sichert die Kinderkonten samt PIN-Prüfwerten. Der Elternzugang bleibt außerhalb der Datei."""
    payload = dict(
        format="MamaPapaBank-2",
        withdrawals=[dict(r) for r in db.execute("SELECT * FROM withdrawals ORDER BY id")],
        accounts=[dict(r) for r in db.execute("SELECT * FROM accounts WHERE id>0 ORDER BY id")],
        entries=[dict(r) for r in db.execute("SELECT * FROM entries ORDER BY id")],
    )
    result = dict(payload=payload, checksum=checksum(payload))
    check(len(json.dumps(result)) <= MAX_BACKUP, "Bitte die SQLite-Datei direkt sichern.")
    return result


def restore(db, data, day):
    """Ersetzt die Kinderkonten und prüft beim Einlesen jede Buchung gegen ihren Kontostand."""
    # Der Import läuft in der Transaktion von do_POST. Auch nach den DELETE-Befehlen
    # stellt ein Fehler den vorherigen Datenbestand wieder her.
    payload = data["payload"]
    check(payload["format"] in ("MamaPapaBank-1", "MamaPapaBank-2") and checksum(payload) == data["checksum"])
    check(isinstance(payload["accounts"], list) and isinstance(payload["entries"], list))
    db.execute("DELETE FROM withdrawals")
    db.execute("DELETE FROM balance_notices")
    db.execute("DELETE FROM entries")
    db.execute("DELETE FROM accounts WHERE id>0")
    names = set()
    processed = {}
    # Erst die Konten einlesen. Über processed prüfen wir später, ob Konto und Datum
    # jeder Buchung zu den gesicherten Daten passen.
    for a in payload["accounts"]:
        owner = a["id"]
        check(type(owner) is int and 0 < owner < 2**53 and owner not in processed)
        name = a["name"]
        check(isinstance(name, str) and 0 < len(name.strip()) <= 24 and len(name) <= 24)
        check(name.casefold() not in names)
        names.add(name.casefold())
        check(re.fullmatch(r"[a-f0-9]{32}:[a-f0-9]{64}", a["pin"]))
        for key, limit in (("avatar", 7), ("weekday", 6), ("weekly", 99999999),
                           ("rate", 10000), ("show_pin", 1)):
            check(type(a[key]) is int and 0 <= a[key] <= limit)
        processed[owner] = date.fromisoformat(a["processed"])
        check(date(2000, 1, 1) <= processed[owner] <= day)
        check(processed[owner].isoformat() == a["processed"])
        db.execute("""INSERT INTO accounts(id,name,avatar,pin,weekly,weekday,rate,processed,show_pin)
                      VALUES(:id,:name,:avatar,:pin,:weekly,:weekday,:rate,:processed,:show_pin)""", a)
    # Die Reihenfolge bestimmt den Kontostand. Jede Zeile wird nachgerechnet.
    # Historische Buchungen lösen dabei keine Münzanimation aus.
    for e in payload["entries"]:
        owner, amount, kind = e["owner"], e["amount"], e["kind"]
        check(type(owner) is int and owner in processed)
        check(type(amount) is int and amount != 0 and (amount < 0) == (kind == "Abheben"))
        check(kind in ("Aufladen", "Abheben", "Zinsen", "Taschengeld"))
        check(isinstance(e["subject"], str) and len(e["subject"]) <= 80)
        booked = date.fromisoformat(e["day"])
        check(booked <= processed[owner])
        book(db, owner, booked, kind, amount, e["subject"], importing=True)
        check(balance(db, owner) == e["balance"])
    # Erst das zweite Dateiformat enthält auch Auszahlungsanfragen.
    if payload["format"] == "MamaPapaBank-2":
        check(isinstance(payload["withdrawals"], list))
        for w in payload["withdrawals"]:
            check(type(w["owner"]) is int and w["owner"] in processed)
            check(type(w["amount"]) is int and 0 < w["amount"] <= 99999999)
            check(type(w["rejected"]) is int and w["rejected"] in (0, 1))
            check(isinstance(w["subject"], str) and len(w["subject"]) <= 80)
            check(date.fromisoformat(w["day"]) <= processed[w["owner"]])
            db.execute("""INSERT INTO withdrawals(owner,day,amount,subject,rejected)
                          VALUES(:owner,:day,:amount,:subject,:rejected)""", w)
    settle(db, day)


def verify_pin(db, owner, pin, now):
    """Prüft die PIN und zählt Fehlversuche je Konto auf diesem Server."""
    row = db.execute("SELECT pin FROM accounts WHERE id=?", (owner,)).fetchone()
    check(row, "Konto nicht gefunden.")
    # Nach fünf Fehlversuchen muss zunächst einer aus dem Zeitfenster von 60 Sekunden fallen.
    recent = [t for t in failures.get(owner, []) if now-t < 60]
    check(len(recent) < 5, "Zu viele Versuche. Bitte eine Minute warten.")
    if not secrets.compare_digest(pin_hash(pin, row[0].split(":")[0]), row[0]):
        failures[owner] = recent + [now]
        raise ValueError("Die PIN stimmt nicht.")
    failures.pop(owner, None)


def create_recovery_code(db):
    """Gibt einen neuen Einmalcode zurück. In der Datenbank bleibt nur sein Prüfwert."""
    check(db.execute("SELECT 1 FROM accounts WHERE id=0").fetchone(),
          "Die Bank ist noch nicht eingerichtet.")
    raw = secrets.token_hex(16)
    db.execute("UPDATE bank_settings SET recovery_hash=?", (hashlib.sha256(raw.encode()).digest(),))
    return "-".join(raw[i:i+4] for i in range(0, len(raw), 4))


def recover_parent(db, code, pin):
    """Verbraucht den Code, ersetzt die Eltern-PIN und beendet alle bisherigen Elternsitzungen."""
    stored = db.execute("SELECT recovery_hash FROM bank_settings").fetchone()[0]
    raw = code.strip().replace("-", "").lower()
    check(stored and secrets.compare_digest(stored, hashlib.sha256(raw.encode()).digest()),
          "Der Wiederherstellungscode ist ungültig oder wurde schon verwendet.")
    db.execute("UPDATE accounts SET pin=? WHERE id=0", (pin_hash(pin),))
    db.execute("UPDATE bank_settings SET recovery_hash=NULL")
    failures.pop(0, None)
    for key, (user, _) in list(sessions.items()):
        if user == 0:
            del sessions[key]


def api(db, action, data, token):
    """Verarbeitet eine Aktion und liefert je nach Aufgabe eine Kontoansicht oder ein Einzelergebnis."""
    day = today()
    # Für die Sitzungsdauer zählt die verstrichene Zeit, unabhängig von Änderungen der Uhrzeit.
    now = time.monotonic()
    for key, (_, until) in list(sessions.items()):
        if until <= now:
            del sessions[key]
    # Vor der Anmeldung braucht die Profilwahl nur Name, Bild, Nummer und PIN-Anzeige.
    if action == "start":
        return dict(version=VERSION, setup=not db.execute("SELECT 1 FROM accounts WHERE id=0").fetchone(),
                    children=[dict(r) for r in db.execute("SELECT id,name,avatar,show_pin FROM accounts WHERE id>0")])
    if action == "logout":
        sessions.pop(token, None)
        return {}
    # owner bezeichnet das angefragte Konto. Wer wirklich angemeldet ist,
    # ermitteln wir später unabhängig davon aus dem Sitzungsschlüssel.
    owner = data.get("id", 0)
    check(type(owner) is int and 0 <= owner < 2**63)
    pin = data.get("pin", "")
    check(isinstance(pin, str))
    if action in ("setup", "create", "login", "recover", "recovery_code", "delete", "approve_here") or pin:
        check(re.fullmatch(r"[0-9]{4,10}", pin), "Die PIN braucht 4 bis 10 Ziffern.")
    if action == "recover":
        recover_parent(db, data["code"], pin)
        return {}
    if action == "setup":
        check(owner == 0 and not db.execute("SELECT 1 FROM accounts").fetchone(),
              "Die Bank ist bereits eingerichtet.")
        db.execute("INSERT INTO accounts(id,pin) VALUES(0,?)", (pin_hash(pin),))
    if action == "login":
        verify_pin(db, owner, pin, now)
    if action in ("setup", "login"):
        token = secrets.token_urlsafe(32)
        # Die Sitzung endet nach 15 Minuten. Automatische Abfragen verlängern sie nicht.
        sessions[token] = (owner, now+900)
        return dict(token=token)
    if token not in sessions:
        raise PermissionError
    # Ab hier ist eine Sitzung erforderlich. Kinder dürfen ausschließlich die
    # aufgeführten Aktionen für ihr eigenes Konto ausführen.
    role = sessions[token][0]
    if role and (action not in ("view", "withdraw", "cancel_withdrawal", "dismiss", "claim_change", "approve_here") or owner != role):
        raise PermissionError
    if action == "recovery_code":
        verify_pin(db, 0, pin, now)
        return dict(code=create_recovery_code(db))
    if action == "claim_change":
        check(type(data["entry"]) is int)
        # Nur ein Fenster kann denselben Hinweis abholen. Die Buchungsnummer verhindert,
        # dass eine verspätete Antwort den Hinweis für eine neuere Buchung löscht.
        claimed = db.execute("DELETE FROM balance_notices WHERE owner=? AND viewer=? AND entry=?",
                             (owner, role, data["entry"]))
        return dict(claimed=claimed.rowcount == 1)
    if action in ("withdraw", "cancel_withdrawal", "dismiss", "approve_here") and not role:
        raise PermissionError
    # Vor Änderungen noch fällige Buchungen nach den bisherigen Einstellungen abrechnen.
    settle(db, day)
    if action == "backup":
        return backup(db)
    if action == "restore":
        try:
            restore(db, data, day)
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError, sqlite3.IntegrityError):
            raise ValueError("Ungültige Sicherung. Die bisherigen Konten bleiben erhalten.") from None
        # Nach dem Import können Kontonummern anderen Kindern gehören.
        # Nur die Elternsitzung, die den Import gestartet hat, bleibt gültig.
        for key in list(sessions):
            if key != token:
                del sessions[key]
        owner = 0
    elif action == "create":
        name, avatar = data["name"].strip(), data["avatar"]
        check(0 < len(name) <= 24 and type(avatar) is int and 0 <= avatar < 8)
        check(all(name.casefold() != r[0].casefold() for r in db.execute(
            "SELECT name FROM accounts WHERE id>0")), "Dieser Name ist schon vergeben.")
        # Eine gelöschte Nummer könnte noch in einem geöffneten Elternfenster stehen.
        # Ein neues Kind bekommt deshalb eine höhere Nummer.
        owner = db.execute("""SELECT MAX(last_child, (SELECT MAX(id) FROM accounts)) + 1
                              FROM bank_settings""").fetchone()[0]
        db.execute("INSERT INTO accounts(id,name,avatar,pin,processed) VALUES(?,?,?,?,?)",
                   (owner, name, avatar, pin_hash(pin), day.isoformat()))
    elif action == "delete":
        check(owner > 0, "Nur Kinderkonten können gelöscht werden.")
        verify_pin(db, 0, pin, now)
        account = db.execute("SELECT name FROM accounts WHERE id=?", (owner,)).fetchone()
        # Name und Guthaben müssen noch mit dem bestätigten Löschdialog übereinstimmen.
        check(account and account["name"] == data["name"] and balance(db, owner) == data["balance"],
              "Das Konto hat sich geändert. Bitte öffne es erneut.")
        db.execute("UPDATE bank_settings SET last_child=MAX(last_child, ?)", (owner,))
        db.execute("DELETE FROM balance_notices WHERE owner=?", (owner,))
        db.execute("DELETE FROM withdrawals WHERE owner=?", (owner,))
        db.execute("DELETE FROM entries WHERE owner=?", (owner,))
        db.execute("DELETE FROM accounts WHERE id=?", (owner,))
        failures.pop(owner, None)
        for key, (user, _) in list(sessions.items()):
            if user == owner:
                del sessions[key]
        owner = 0
    elif action != "view":
        check(owner and db.execute("SELECT 1 FROM accounts WHERE id=?", (owner,)).fetchone())
        if action == "approve_here":
            # Die Eltern-PIN erlaubt genau diese Freigabe. Die Sitzung gehört weiter dem Kind.
            verify_pin(db, 0, pin, now)
            action = "approve"
        if action in ("approve", "reject", "cancel_withdrawal", "dismiss"):
            key = data["withdrawal"]
            check(type(key) is int)
            w = db.execute("SELECT * FROM withdrawals WHERE id=? AND owner=?", (key, owner)).fetchone()
            # Nur abgelehnte Anfragen lassen sich mit „Verstanden“ ausblenden (dismiss).
            # Freigeben, Ablehnen oder Zurückziehen ist nur bei offenen Anfragen möglich.
            check(w and w["rejected"] == (action == "dismiss"), "Die Anfrage wurde bereits bearbeitet.")
            if action == "reject":
                db.execute("UPDATE withdrawals SET rejected=1 WHERE id=?", (key,))
            else:
                # Nur bei Freigabe fließt Geld ab. Betrag und Grund stammen aus der
                # gespeicherten Anfrage. book() prüft das aktuelle Guthaben noch einmal.
                if action == "approve":
                    book(db, owner, day, "Abheben", -w["amount"], w["subject"])
                db.execute("DELETE FROM withdrawals WHERE id=?", (key,))
        elif action == "settings":
            weekly, rate, weekday = number(data["weekly"]), number(data["rate"]), data["weekday"]
            check(type(weekday) is int and 0 <= weekday <= 6 and rate <= 10000,
                  "Der Jahreszins muss zwischen 0 und 100 % liegen.")
            db.execute("UPDATE accounts SET weekly=?,weekday=?,rate=? WHERE id=?",
                       (weekly, weekday, rate, owner))
            if "show_pin" in data:
                check(type(data["show_pin"]) is bool)
                db.execute("UPDATE accounts SET show_pin=? WHERE id=?", (data["show_pin"], owner))
            if pin:
                db.execute("UPDATE accounts SET pin=? WHERE id=?", (pin_hash(pin), owner))
                for key, (user, _) in list(sessions.items()):
                    if user == owner:
                        del sessions[key]
        else:
            check(action in ("Aufladen", "Abheben", "withdraw"))
            amount, subject = number(data["amount"]), data["subject"].strip()
            check(amount > 0 and len(subject) <= 80)
            check(action == "Aufladen" or subject, "Bitte gib einen Grund ein.")
            # Ein anderes Gerät könnte seit der Vorschau schon Geld gebucht haben.
            check(data["balance"] == balance(db, owner),
                  "Der Kontostand hat sich geändert. Bitte Konto erneut öffnen.")
            if action == "withdraw":
                check(pin, "Bitte gib deine PIN ein.")
                verify_pin(db, owner, pin, now)
                check(amount <= balance(db, owner), "Das Guthaben reicht nicht aus.")
                # Die Kinder-PIN bestätigt die Anfrage. Der Kontostand bleibt bis zur Freigabe gleich.
                db.execute("INSERT INTO withdrawals(owner,day,amount,subject) VALUES(?,?,?,?)",
                           (owner, day.isoformat(), amount, subject))
            else:
                book(db, owner, day, action, amount if action == "Aufladen" else -amount, subject)
    # Eltern sehen alle Kinder, das Kind nur sich selbst. Die Buchungsliste gehört
    # immer zum ausgewählten Konto. PIN-Prüfwerte werden hier nicht mitgeschickt.
    rows = db.execute("""SELECT id,name,avatar,weekly,weekday,rate,show_pin FROM accounts
                         WHERE id>0 AND (?=0 OR id=?) ORDER BY id""", (role, role))
    accounts = [dict(r, balance=balance(db, r["id"])) for r in rows]
    if not any(a["id"] == owner for a in accounts):
        owner = accounts[0]["id"] if accounts else 0
    entries = [dict(r) for r in db.execute("SELECT * FROM entries WHERE owner=? ORDER BY id DESC", (owner,))]
    # Eltern brauchen die offenen Anfragen aller Kinder für die Markierung der Reiter.
    # Ein Kind sieht auch seine eigenen Ablehnungen, bis es sie bestätigt.
    withdrawals = [dict(r) for r in db.execute("""
        SELECT * FROM withdrawals WHERE (?=0 AND rejected=0) OR owner=? ORDER BY id
        """, (role, role))]
    notice = db.execute("SELECT entry,previous FROM balance_notices WHERE owner=? AND viewer=?",
                        (owner, role)).fetchone()
    return dict(accounts=accounts, entries=entries, withdrawals=withdrawals,
                change=dict(notice) if notice else None,
                id=owner, parent=role == 0, today=day.isoformat())


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def send(self, body, status=200, mime="application/json"):
        """Sendet strukturierte Daten als JSON oder gibt fertige Datei- und PDF-Daten direkt aus."""
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        # Der Browser soll Kontodaten und Sicherungen nicht im HTTP-Cache behalten.
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        """Liefert die Startseite, die bekannten Webdateien und den Status für Docker."""
        if self.path == "/health":
            return self.send({"ok": True, "version": VERSION})
        path = "/index.html" if self.path == "/" else self.path
        if path not in ("/index.html", "/app.js", "/style.css", "/pig.svg"):
            return self.send({}, 404)
        self.send((WEB / path[1:]).read_bytes(), mime=mimetypes.guess_type(path)[0])

    def do_POST(self):
        """Liest JSON, ruft die Banklogik auf und übersetzt Fehler in HTTP-Antworten."""
        try:
            size = int(self.headers.get("Content-Length", "0"))
            # Nur die Wiederherstellung benötigt Platz für eine vollständige Sicherung.
            limit = MAX_BACKUP if self.path == "/api/restore" else 4096
            check(0 < size <= limit and self.headers.get("Content-Type") == "application/json")
            check(self.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin")
            data = json.loads(self.rfile.read(size))
            check(isinstance(data, dict))
            with transaction() as db:
                # Ein PDF nutzt dieselbe Rechteprüfung und dieselben Daten wie die Kontoansicht.
                # Die PDF-Erstellung selbst erfolgt erst nach dem Freigeben der Datenbank.
                export = self.path == "/api/statement"
                action = "view" if export else self.path.removeprefix("/api/")
                result = api(db, action, data, self.headers.get("Authorization"))
            if export:
                check(any(a["id"] == result["id"] for a in result["accounts"]), "Konto nicht gefunden.")
                return self.send(statement(result), mime="application/pdf")
        except PermissionError:
            return self.send({"error": "Bitte neu anmelden."}, 401)
        except ValueError as exc:
            return self.send({"error": str(exc)}, 400)
        except (KeyError, TypeError, AttributeError, OverflowError, RecursionError):
            return self.send({"error": "Ungültige Eingabe."}, 400)
        self.send(result)


if __name__ == "__main__":
    os.umask(0o077)
    # Der lokale Docker-Befehl erzeugt einen Ersatzcode und beendet sich sofort.
    # Dafür muss die Bank bereits eingerichtet sein.
    if sys.argv[1:] == ["recovery-code"]:
        if not DB.exists():
            sys.exit("Keine Bankdaten gefunden.")
        with transaction() as db:
            code = create_recovery_code(db)
        print("Einmaliger Wiederherstellungscode für die Eltern-PIN")
        print(code)
        sys.exit(0)
    init()
    threading.Thread(target=scheduler, daemon=True).start()
    ThreadingHTTPServer((os.getenv("BIND", "127.0.0.1"), 8000), Handler).serve_forever()
