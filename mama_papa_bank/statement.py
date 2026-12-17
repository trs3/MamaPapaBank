"""Erstellt aus der Kontoansicht einen vollständigen PDF-Auszug im Arbeitsspeicher."""
from datetime import date
from io import BytesIO
from pathlib import Path
from threading import Lock

import reportlab
from reportlab.lib.pagesizes import A4
from textwrap import wrap
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

# Die Schriften liegen ReportLab bei. Der Container braucht keine installierten Systemschriften.
fonts = Path(reportlab.__file__).parent / "fonts"
for name, filename in (("Vera", "Vera.ttf"), ("VeraBold", "VeraBd.ttf")):
    pdfmetrics.registerFont(TTFont(name, str(fonts / filename)))
# Alle Anfragen teilen sich die eingebundenen Schriften. Die Sperre verhindert,
# dass zwei PDF-Exporte gleichzeitig an denselben Schriftobjekten arbeiten.
font_lock = Lock()
INK, MUTED, GREEN, RED = "#1b2840", "#526078", "#087157", "#b13b2e"


def euros(cents):
    """Formatiert Cent wie in der App. Aus 500 wird „5 €“, aus 550 wird „5,50 €“."""
    whole, fraction = divmod(abs(cents), 100)
    number = f"{whole:,}".replace(",", ".")
    if fraction:
        number += f",{fraction:02}"
    return ("−" if cents < 0 else "") + number + " €"


def german_date(day):
    """Wandelt das gespeicherte Datum für die schmale Datumsspalte in Tag.Monat.Jahr um."""
    return date.fromisoformat(day).strftime("%d.%m.%Y")


def statement(view):
    """Wählt das geöffnete Konto aus den bereits vom Server freigegebenen Konten aus."""
    account = next(a for a in view["accounts"] if a["id"] == view["id"])
    with font_lock:
        return render(account, view["entries"], german_date(view["today"]))


def render(account, entries, today):
    """Zeichnet alle Seiten auf A4 und liefert die fertige Datei als Bytes zurück."""
    output = BytesIO()
    # Alle Maße sind Punkte. Der Ursprung liegt links unten. Kleinere y-Werte
    # rücken die nächste Buchung weiter nach unten.
    pdf = Canvas(output, pagesize=A4)
    pdf.setTitle("MamaPapaBank · Kontoauszug")
    pdf.setAuthor("MamaPapaBank")

    def text(x, y, value, size=10, bold=False, color=INK, right=False, width=None):
        """Zeichnet eine Zeile und verkleinert die Schrift bei Bedarf bis zur angegebenen Breite."""
        font = "VeraBold" if bold else "Vera"
        if width:
            size = min(size, size * width / max(1, pdfmetrics.stringWidth(value, font, size)))
        pdf.setFillColor(color)
        pdf.setFont(font, size)
        (pdf.drawRightString if right else pdf.drawString)(x, y, value)

    def start_page():
        """Wiederholt Kopf, Summen und Fußzeile. Der Rückgabewert ist die erste freie Zeilenhöhe."""
        text(36, 794, "MamaPapaBank", 13, True, GREEN)
        text(559, 794, "Stand vom " + today, 10, False, MUTED, True)
        text(36, 753, "Kontoauszug", 26, True)
        text(559, 753, account["name"], 17, True, right=True, width=290)
        pdf.setFillColor("#e0f8ef")
        pdf.roundRect(36, 656, 523, 72, 12, stroke=0, fill=1)
        for x, label, amount, color in totals:
            text(x, 704, label, 10, True)
            text(x, 675, euros(amount), 17, True, color, width=155)
        text(36, 625, "Datum", 10, True, MUTED)
        text(118, 625, "Buchung und Betreff", 10, True, MUTED)
        text(440, 625, "Betrag", 10, True, MUTED, True)
        text(559, 625, "Kontostand", 10, True, MUTED, True)
        text(36, 32, f"Alle Buchungen seit Kontoeröffnung ({len(entries)})", 9, color=MUTED)
        text(559, 32, f"Seite {pdf.getPageNumber()}", 9, color=MUTED, right=True)
        return 614

    # Jedes Konto startet bei null. Alle Eingänge abzüglich des heutigen Guthabens
    # ergeben daher die Summe der Ausgaben. Offene Anfragen zählen noch nicht.
    income = sum(e["amount"] for e in entries if e["amount"] > 0)
    totals = [(50, "Eingänge", income, GREEN),
              (220, "Ausgänge", income - account["balance"], RED),
              (390, "Kontostand", account["balance"], INK)]
    y = start_page()
    if not entries:
        text(36, y - 24, "Noch keine Buchungen.", color=MUTED)
    # Die App zeigt die jüngste Buchung zuerst. Auf dem Auszug lesen wir von der
    # ersten Buchung bis zum aktuellen Stand.
    for entry in reversed(entries):
        lines = wrap(entry["subject"], width=33)
        # Jede weitere Betreffzeile braucht 13 Punkte Platz. Vor dem Zeichnen prüfen,
        # ob die gesamte Buchung noch oberhalb der Fußzeile Platz hat.
        height = 32 + 13 * len(lines)
        if y - height < 55:
            pdf.showPage()
            y = start_page()
        pdf.setStrokeColor("#dce4ef")
        pdf.line(36, y, 559, y)
        text(36, y - 20, german_date(entry["day"]), 9)
        text(118, y - 20, entry["kind"], 10, True)
        for index, line in enumerate(lines):
            text(118, y - 33 - 13 * index, line, 9, color=MUTED, width=201)
        amount = entry["amount"]
        text(440, y - 20, ("+" if amount > 0 else "") + euros(amount),
             10, True, GREEN if amount > 0 else RED, True, 110)
        text(559, y - 20, euros(entry["balance"]), 10, True, right=True, width=110)
        y -= height
    pdf.save()
    return output.getvalue()
