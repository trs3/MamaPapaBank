# MamaPapaBank

Ein virtuelles Taschengeldkonto für jedes Kind. Die Eltern verwalten das Bargeld und buchen Einzahlungen und Abhebungen. Die Kinder können nach dem Anmelden ihr Guthaben und alle eigenen Buchungen sehen. Die App bewegt kein echtes Geld und braucht im Betrieb keinen Cloud-Dienst.

Die installierte Version steht unten auf jeder Seite. Alle Änderungen stehen im [Versionsverlauf](mama_papa_bank/CHANGELOG.md).

## Home Assistant

1. Im App-Store (Add-on-Store) unter **Repositories** die Adresse `https://github.com/trs3/MamaPapaBank` hinzufügen.
2. **MamaPapaBank** installieren und starten. Unterstützt werden amd64 und aarch64.
3. Über **Weboberfläche öffnen** oder `http://IP-DES-HA-SERVERS:3002` aufrufen. Bei der ersten Einrichtung sofort die Eltern-PIN festlegen. Der erste Besucher richtet die Bank ein.

Die App nutzt einen eigenen Port. Der Supervisor speichert die SQLite-Daten in /data. Die App in die Home-Assistant-Sicherung aufnehmen.

## Docker Compose

Mit Docker Desktop oder Docker Engine mit Compose v2 starten.

```sh
git clone https://github.com/trs3/MamaPapaBank.git
cd MamaPapaBank
docker compose up -d --build
docker compose ps
```

[Bank öffnen](http://localhost:3002) und Eltern-PIN setzen. Für Zugriff im Heimnetz danach `APP_HOST=0.0.0.0` in eine lokale Datei namens `.env` schreiben und `docker compose up -d` erneut ausführen. Optional mit `APP_PORT=3003` einen anderen Port wählen. Für Updates `git pull --ff-only` und erneut `docker compose up -d --build` ausführen.

Die Daten bleiben im Volume bank-data. **docker compose down -v löscht die Konten.** Für eine Sicherung die App stoppen, die Datei kopieren und die App wieder starten.

```sh
docker compose stop bank
docker compose cp bank:/data/bank.sqlite3 ./sicherung.sqlite3
docker compose start bank
```

## Fertiges Docker-Image

Unter [Releases](https://github.com/trs3/MamaPapaBank/releases) stehen nach erfolgreichem Build die Images für AMD64 und ARM64 (aarch64) mit SHA-256-Prüfsummen bereit. Für eine neue Installation auf einem Mac mit Apple-Chip das aarch64-Archiv herunterladen und im Downloadordner ausführen.

```sh
docker load -i mamapapabank-1.9.0-aarch64.tar.gz
docker run -d --name mamapapabank --restart unless-stopped -p 127.0.0.1:3002:8000 -v mamapapabank-data:/data mamapapabank:1.9.0
```

Auf einem Intel- oder AMD-Rechner das amd64-Archiv verwenden. Eine bestehende Compose-Installation weiterhin mit Compose aktualisieren, damit sie ihr bisheriges Datenvolume nutzt.

## Nutzung

- **Elternzugang** öffnen und mit **+ Konto** Name, Tierbild und Kinder-PIN festlegen. Die PIN darf 4 bis 10 Ziffern enthalten. Eine vergessene Kinder-PIN lässt sich unter **Einstellungen** ersetzen.
- Unter **Aufladen** erhaltenes Bargeld eintragen. Unter **Geld abheben** eine Auszahlung mit Grund buchen. Beim Aufladen bleibt der Betreff freiwillig. Fehler durch eine Gegenbuchung mit erklärendem Betreff korrigieren.
- Kinder wählen **Geld abheben**, geben Betrag und Grund ein und prüfen Rechnung und Balken. Nach **Abheben** die eigene PIN eingeben und **Anfrage senden** wählen.
- Solange eine Auszahlung auf Freigabe wartet, kann das Kind sie mit **Anfrage löschen** zurückziehen. Nach der Bestätigung verschwindet die Anfrage auch aus dem Elternbereich. Das Guthaben bleibt unverändert.
- Für eine direkte Freigabe am Kindergerät bei der offenen Anfrage **Hier freigeben** wählen. Als Elternteil Kind, Betrag und Grund prüfen und mit der bestehenden Eltern-PIN bestätigen. Die Freigabe gilt nur für diese Anfrage. Das Kind bleibt angemeldet. Bei Abbruch bleibt die Anfrage offen.
- Im Elternbereich sind Konten mit offenen Auszahlungen durch **Anfrage** markiert. Das Konto öffnen und **Freigeben** oder **Ablehnen** wählen. Nur bei Freigabe wird der Betrag abgezogen. Die App prüft dann erneut das Guthaben. Eine Ablehnung sieht das Kind bis zur Bestätigung mit **Verstanden**.
- Bei einer Änderung zählt das Guthaben zum neuen Betrag. Danach regnet es bei einem höheren Stand Münzen. Bei einem niedrigeren Stand steigen Münzen aus dem Schweinchen auf und verpuffen. Eltern und Kind sehen jeweils die Änderung seit dem letzten Aufruf oder der letzten Aktualisierung. Bei aktivierter Einstellung „Bewegung reduzieren“ entfällt die Animation.
- Eine Buchung antippen, um Datum, Rechnung und Balken zu sehen. Bei 5 € von 20 € zeigt der rote Anteil des Balkens 25 % an. Grün bleiben 15 €. Bei Einzahlungen zeigt der grüne Anteil, wie viel vom neuen Guthaben gerade hinzugekommen ist.
- **Kontoverlauf** links neben dem PDF-Button öffnet und schließt die Kurve der letzten 30 Tage. Der gelbe Punkt rechts zeigt das heutige Guthaben. Einen Tag antippen oder mit den Pfeiltasten auswählen, um Datum und Betrag zu sehen.
- Über **Kontoauszug (PDF)** laden Eltern und Kinder alle Buchungen des ausgewählten Kontos seit der Eröffnung herunter. Der Auszug enthält Ein- und Ausgänge sowie den Kontostand nach jeder Buchung. Zum Wiederherstellen der Bank dient das separate JSON-Backup.
- **Einstellungen** gelten pro Kind. Für 2 € jeden Sonntag den Wochenbetrag 2 und Sonntag auswählen. Der erste Termin ist der nächste passende Tag ab morgen. 0 deaktiviert die Zahlung.
- Der Jahreszins wird am Monatsersten durch zwölf geteilt und auf den letzten Stand des Vormonats angewandt, auch im ersten angefangenen Monat. Bei 100 € und 6 % sind das 0,50 €. Die App rundet auf ganze Cent und lässt Nullbuchungen aus. Am selben Tag fälliges Taschengeld folgt nach den Zinsen. Auch hier deaktiviert 0 die Funktion.
- Die App prüft alle 30 Sekunden und beim Kontozugriff auf fällige Buchungen nach Berliner Ortszeit. Nach einem Neustart holt sie versäumte Termine nach.
- Zum Wechseln **Abmelden** wählen. Das Kind tippt auf seinen Namen und gibt seine PIN ein. Die Sitzung endet nach 15 Minuten oder beim Neuladen.
- Beim Anmelden sehen Kinder ihre PIN während der Eingabe. Unter **Einstellungen** lässt sich **Kinder-PIN beim Anmelden und Abheben anzeigen** für jedes Kind einzeln ausschalten. Die Eltern-PIN bleibt verdeckt.

## Kinderkonto löschen

Im Elternbereich das Kind wählen und **Einstellungen → Konto löschen** öffnen. Guthaben prüfen und bei Bedarf **Backup herunterladen** wählen. Die Eltern-PIN eingeben, das Häkchen setzen und **Endgültig löschen** wählen. Alle Buchungen und Auszahlungsanfragen dieses Kindes werden entfernt. Andere Kinderkonten bleiben erhalten. Bereits gespeicherte Backups werden nicht verändert.

## PIN vergessen

**Kinder-PIN** – Im Elternbereich das Kind auswählen, unter **Einstellungen** eine neue Kinder-PIN eintragen und speichern.

**Eltern-PIN** – Vorsorglich im Elternbereich unter **Wiederherstellungscode** mit der aktuellen Eltern-PIN einen Code erstellen. Er wird einmal angezeigt. Wer ihn kennt, kann eine neue Eltern-PIN setzen. Getrennt von der JSON-Sicherung aufbewahren. Diese enthält keinen Wiederherstellungscode.

Bei Bedarf **Elternzugang → PIN vergessen?** öffnen, den Code und zweimal die neue Eltern-PIN eingeben und speichern. Die bisherigen Eltern-Sitzungen enden. Kinderkonten und Buchungen bleiben erhalten. Danach einen neuen Code erstellen. Jeder neu erzeugte Code ersetzt den bisherigen.

Bei Docker Compose lässt sich auch ohne die alte PIN im Projektordner ein Code erzeugen.

```sh
docker compose exec bank python server.py recovery-code
```

## Backup und Wiederherstellung

Im Elternbereich **Backup & Wiederherstellung** öffnen und **Backup herunterladen** wählen. Die JSON-Datei enthält alle Kinderkonten, Buchungen, Auszahlungsanfragen, Einstellungen und die Prüfwerte der Kinder-PINs. Sie ist unverschlüsselt. Vertraulich aufbewahren und regelmäßig auf einem zweiten Gerät sichern.

Zum Wiederherstellen auf einer neuen Installation zuerst die Eltern-PIN einrichten. Vor dem Ersetzen vorhandener Konten den aktuellen Stand sichern. Dann im selben Dialog die JSON-Datei auswählen, das Ersetzen bestätigen und **Wiederherstellen** wählen. Alle Kinderkonten werden ersetzt. Die aktuelle Eltern-PIN bleibt bestehen. Seit der Sicherung fällige automatische Zahlungen werden nachgeholt. Nur eigene, unveränderte Sicherungen verwenden.

## Hinweise zum Betrieb

Nur im vertrauten Heimnetz betreiben. Namen und Tierbilder sind auf dem Anmeldebildschirm sichtbar. Eigene PINs für die App wählen und keine echten Bank-PINs verwenden. Der direkte HTTP-Zugriff ist unverschlüsselt. Für verschlüsselte Verbindungen einen HTTPS-Reverse-Proxy einsetzen. Die Datenbank und Sicherungen vertraulich behandeln.

## Entwicklung

Python 3.11 oder neuer mit Zeitzonendaten für Europe/Berlin und ReportLab für die PDF-Ausgabe verwenden. Die lokale Entwicklungsversion lauscht auf 127.0.0.1, Port 8000.

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r mama_papa_bank/requirements.txt
python3 -m unittest discover -s tests -v
DATA_DIR=./data python3 mama_papa_bank/server.py
```

### Wo finde ich was im Quellcode?

Wer den Ablauf einer Abhebung nachvollziehen möchte, kann mit einem Beispiel beginnen. Ein Kind möchte von seinen 20 € genau 5 € abheben.

1. In [app.js](mama_papa_bank/web/app.js) öffnet `book()` den Dialog. `withdrawalPreview()` zeigt die Rechnung und färbt ein Viertel des Balkens rot. Das Kind sieht das mögliche Ergebnis von 15 €.
2. Nach der Kinder-PIN sendet `request()` die Aktion `withdraw`. In [server.py](mama_papa_bank/server.py) prüft `api()` die Anfrage und legt sie in der Tabelle `withdrawals` ab. Der Kontostand beträgt weiterhin 20 €.
3. Bei der Freigabe ruft der Server seine eigene Funktion `book()` mit −500 Cent auf. Sie prüft das Guthaben erneut und speichert danach die Buchung mit dem neuen Stand von 1.500 Cent. Wenn das Kind die offene Anfrage stattdessen zurückzieht, entfällt dieser Schritt.
4. Zurück im Browser baut `render()` die Kontoansicht auf. `showChange()` prüft, ob die Änderung noch angezeigt werden soll. `countBalance()` zählt auf 15 € herunter, dann lässt `spendCoins()` Münzen aus dem Schweinchen aufsteigen.

| Datei | Aufgabe |
| --- | --- |
| [index.html](mama_papa_bank/web/index.html) | Enthält das Grundgerüst mit Kopfzeile, Hauptbereich, Dialog und Meldungen. |
| [style.css](mama_papa_bank/web/style.css) | Bestimmt Farben, Abstände und die Anordnung auf Handy und Desktop. |
| [pig.svg](mama_papa_bank/web/pig.svg) | Zeichnet das Sparschwein. Bei Änderungen am Münzschlitz auch `pigSlot()` in JavaScript prüfen. |
| [statement.py](mama_papa_bank/statement.py) | Erstellt den PDF-Auszug aus der freigegebenen Kontoansicht. |
| [test_bank.py](tests/test_bank.py) | Prüft die Abläufe mit einer temporären Datenbank und einem steuerbaren Datum. |
| [Dockerfile](mama_papa_bank/Dockerfile) und [docker-compose.yml](docker-compose.yml) | Legen den Inhalt des Containers, die lokale Portfreigabe und den Speicherort der Daten fest. |
| [repository.yaml](repository.yaml) und [config.json](mama_papa_bank/config.json) | Beschreiben das Repository und die App für Home Assistant. |

### Home-Assistant-Konfiguration

In `config.json` ist `slug` die interne Kennung der App. `version` bezeichnet den Versionsstand und `arch` die unterstützten Prozessorarchitekturen. `ports` ordnet dem internen Port 8000 standardmäßig Port 3002 auf dem Gerät zu. `webui` verweist auf die Oberfläche, `watchdog` auf die Statusabfrage unter `/health`. Bei `backup: cold` wird die App für die Sicherung angehalten.
