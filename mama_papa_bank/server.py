"""Family pocket-money ledger. All amounts in cents, rates in basis points."""
import hashlib
import json
import logging
import mimetypes
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Europe/Berlin")
DB = Path(os.getenv("DATA_DIR", "/data")) / "bank.sqlite3"
WEB = Path(__file__).parent / "web"
sessions = {}
failures = {}


@contextmanager
def transaction():
    with closing(sqlite3.connect(DB, timeout=15)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        yield db


def init():
    DB.parent.mkdir(parents=True, exist_ok=True)
    with transaction() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS accounts(
            id INTEGER PRIMARY KEY, name TEXT UNIQUE, avatar INTEGER, pin TEXT,
            weekly INTEGER DEFAULT 0, weekday INTEGER DEFAULT 6,
            rate INTEGER DEFAULT 0, processed TEXT);
        CREATE TABLE IF NOT EXISTS entries(
            id INTEGER PRIMARY KEY, owner INTEGER, day TEXT, kind TEXT,
            subject TEXT, amount INTEGER, balance INTEGER CHECK(balance >= 0));
        CREATE INDEX IF NOT EXISTS history ON entries(owner, id);
        """)


def balance(db, owner):
    row = db.execute("SELECT balance FROM entries WHERE owner=? ORDER BY id DESC LIMIT 1",
                     (owner,)).fetchone()
    return row[0] if row else 0


def book(db, owner, day, kind, amount, subject=""):
    total = balance(db, owner) + amount
    if total < 0:
        raise ValueError("Das Guthaben reicht nicht aus.")
    db.execute("INSERT INTO entries(owner,day,kind,subject,amount,balance) VALUES(?,?,?,?,?,?)",
               (owner, day.isoformat(), kind, subject, amount, total))


def settle(db, today):
    for a in db.execute("SELECT * FROM accounts WHERE id>0 AND processed<?", (today.isoformat(),)):
        day = date.fromisoformat(a["processed"])
        while day < today:
            day += timedelta(days=1)
            if day.day == 1 and a["rate"]:
                # Round half up on last month's closing balance.
                interest = (balance(db, a["id"]) * a["rate"] + 60000) // 120000
                if interest:
                    book(db, a["id"], day, "Zinsen", interest)
            if a["weekly"] and day.weekday() == a["weekday"]:
                book(db, a["id"], day, "Taschengeld", a["weekly"])
        db.execute("UPDATE accounts SET processed=? WHERE id=?", (day.isoformat(), a["id"]))


def today():
    return datetime.now(ZONE).date()


def scheduler():
    while True:
        try:
            with transaction() as db:
                settle(db, today())
        except Exception:
            logging.exception("Automatische Buchung fehlgeschlagen")
        time.sleep(30)


def pin_hash(pin, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + ":" + hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 600000).hex()


def check(condition, message="Bitte prüfe deine Eingaben."):
    if not condition:
        raise ValueError(message)


def number(value):
    check(type(value) is str and re.fullmatch(r"[0-9]{1,6}([.,][0-9]{1,2})?", value),
          "Bitte einen Betrag mit höchstens zwei Nachkommastellen eingeben.")
    whole, _, digits = value.replace(",", ".").partition(".")
    return int(whole) * 100 + int(digits.ljust(2, "0"))


def api(db, action, data, token):
    day = today()
    now = time.monotonic()
    for key, (_, until) in list(sessions.items()):
        if until <= now:
            del sessions[key]
    if action == "start":
        return dict(setup=not db.execute("SELECT 1 FROM accounts WHERE id=0").fetchone(),
                    children=[dict(r) for r in db.execute("SELECT id,name,avatar FROM accounts WHERE id>0")])
    if action == "logout":
        sessions.pop(token, None)
        return {}
    owner = data.get("id", 0)
    check(type(owner) is int and 0 <= owner < 2**63)
    pin = data.get("pin", "")
    check(isinstance(pin, str))
    if action in ("setup", "create", "login") or pin:
        check(re.fullmatch(r"[0-9]{4,10}", pin), "Die PIN braucht 4 bis 10 Ziffern.")
    if action == "setup":
        check(owner == 0 and not db.execute("SELECT 1 FROM accounts").fetchone(),
              "Die Bank ist bereits eingerichtet.")
        db.execute("INSERT INTO accounts(id,pin) VALUES(0,?)", (pin_hash(pin),))
    if action == "login":
        row = db.execute("SELECT pin FROM accounts WHERE id=?", (owner,)).fetchone()
        check(row, "Konto nicht gefunden.")
        recent = [t for t in failures.get(owner, []) if now-t < 60]
        check(len(recent) < 5, "Zu viele Versuche. Bitte eine Minute warten.")
        if not secrets.compare_digest(pin_hash(pin, row[0].split(":")[0]), row[0]):
            failures[owner] = recent + [now]
            raise ValueError("Die PIN stimmt nicht.")
        failures.pop(owner, None)
    if action in ("setup", "login"):
        token = secrets.token_urlsafe(32)
        sessions[token] = (owner, now+900)
        return dict(token=token)
    if token not in sessions:
        raise PermissionError
    role = sessions[token][0]
    if role and (action != "view" or owner != role):
        raise PermissionError
    settle(db, day)
    if action == "create":
        name, avatar = data["name"].strip(), data["avatar"]
        check(0 < len(name) <= 24 and type(avatar) is int and 0 <= avatar < 8)
        check(all(name.casefold() != r[0].casefold() for r in db.execute(
            "SELECT name FROM accounts WHERE id>0")), "Dieser Name ist schon vergeben.")
        owner = db.execute("INSERT INTO accounts(name,avatar,pin,processed) VALUES(?,?,?,?)",
                           (name, avatar, pin_hash(pin), day.isoformat())).lastrowid
    elif action != "view":
        check(owner and db.execute("SELECT 1 FROM accounts WHERE id=?", (owner,)).fetchone())
        if action == "settings":
            weekly, rate, weekday = number(data["weekly"]), number(data["rate"]), data["weekday"]
            check(type(weekday) is int and 0 <= weekday <= 6 and rate <= 10000,
                  "Der Jahreszins muss zwischen 0 und 100 % liegen.")
            db.execute("UPDATE accounts SET weekly=?,weekday=?,rate=? WHERE id=?",
                       (weekly, weekday, rate, owner))
            if pin:
                db.execute("UPDATE accounts SET pin=? WHERE id=?", (pin_hash(pin), owner))
                for key, (user, _) in list(sessions.items()):
                    if user == owner:
                        del sessions[key]
        else:
            check(action in ("Aufladen", "Abheben"))
            amount, subject = number(data["amount"]), data["subject"].strip()
            check(amount > 0 and len(subject) <= 80)
            check(data["balance"] == balance(db, owner),
                  "Der Kontostand hat sich geändert. Bitte Konto erneut öffnen.")
            book(db, owner, day, action, amount if action == "Aufladen" else -amount, subject)
    rows = db.execute("""SELECT id,name,avatar,weekly,weekday,rate FROM accounts
                         WHERE id>0 AND (?=0 OR id=?) ORDER BY id""", (role, role))
    accounts = [dict(r, balance=balance(db, r["id"])) for r in rows]
    if accounts and not owner:
        owner = accounts[0]["id"]
    entries = [dict(r) for r in db.execute("SELECT * FROM entries WHERE owner=? ORDER BY id DESC", (owner,))]
    return dict(accounts=accounts, entries=entries, id=owner, parent=role == 0, today=day.isoformat())


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def send(self, body, status=200, mime="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            return self.send({"ok": True})
        path = "/index.html" if self.path == "/" else self.path
        if path not in ("/index.html", "/app.js", "/style.css", "/pig.svg"):
            return self.send({}, 404)
        self.send((WEB / path[1:]).read_bytes(), mime=mimetypes.guess_type(path)[0])

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            check(0 < size <= 4096 and self.headers.get("Content-Type") == "application/json")
            check(self.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin")
            data = json.loads(self.rfile.read(size))
            check(isinstance(data, dict))
            with transaction() as db:
                result = api(db, self.path.removeprefix("/api/"), data, self.headers.get("Authorization"))
        except PermissionError:
            return self.send({"error": "Bitte neu anmelden."}, 401)
        except ValueError as exc:
            return self.send({"error": str(exc)}, 400)
        except (KeyError, TypeError, AttributeError, OverflowError):
            return self.send({"error": "Ungültige Eingabe."}, 400)
        self.send(result)


if __name__ == "__main__":
    os.umask(0o077)
    init()
    threading.Thread(target=scheduler, daemon=True).start()
    ThreadingHTTPServer((os.getenv("BIND", "127.0.0.1"), 8000), Handler).serve_forever()
