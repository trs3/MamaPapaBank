# MamaPapaBank

Ein virtuelles Taschengeldkonto für jedes Kind. Die Eltern verwalten das Bargeld und buchen Einzahlungen und Abhebungen. Die Kinder können nach dem Anmelden ihr Guthaben und alle eigenen Buchungen sehen. Die App bewegt kein echtes Geld und braucht im Betrieb keinen Cloud-Dienst.

## Home Assistant

1. Im App-Store (Add-on-Store) unter **Repositories** die Adresse `https://github.com/trs3/MamaPapaBank` hinzufügen.
2. **MamaPapaBank** installieren und starten. Unterstützt werden amd64 und aarch64.
3. Über **Weboberfläche öffnen** oder `http://IP-DES-HA-SERVERS:3002` aufrufen. Bei der ersten Einrichtung sofort die Eltern-PIN festlegen. Der erste Besucher richtet die Bank ein.

Die App nutzt einen eigenen Port wie „Wieder dran!“ und „Was essen wir?“. Der Supervisor speichert die SQLite-Daten in /data. Die App in die Home-Assistant-Sicherung aufnehmen.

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

## Nutzung

- **Elternzugang** öffnen und mit **+ Konto** Name, Tierbild und Kinder-PIN festlegen. Die PIN darf 4 bis 10 Ziffern enthalten. Eine vergessene Kinder-PIN lässt sich unter **Einstellungen** ersetzen.
- Unter **Aufladen** erhaltenes Bargeld eintragen. Unter **Abheben** eine Auszahlung buchen. Der Betreff ist jeweils freiwillig. Fehler durch eine Gegenbuchung mit erklärendem Betreff korrigieren.
- Bei 5 € von 20 € zeigt der rote Anteil des Balkens 25 % an. Grün bleiben 15 €. Bei Einzahlungen zeigt der grüne Anteil, wie viel vom neuen Guthaben gerade hinzugekommen ist.
- **Einstellungen** gelten pro Kind. Für 2 € jeden Sonntag den Wochenbetrag 2 und Sonntag auswählen. Der erste Termin ist der nächste passende Tag ab morgen. 0 deaktiviert die Zahlung.
- Der Jahreszins wird am Monatsersten durch zwölf geteilt und auf den letzten Stand des Vormonats angewandt, auch im ersten angefangenen Monat. Bei 100 € und 6 % sind das 0,50 €. Die App rundet auf ganze Cent und lässt Nullbuchungen aus. Am selben Tag fälliges Taschengeld folgt nach den Zinsen. Auch hier deaktiviert 0 die Funktion.
- Die App prüft alle 30 Sekunden und beim Kontozugriff auf fällige Buchungen nach Berliner Ortszeit. Nach einem Neustart holt sie versäumte Termine nach.
- Zum Wechseln **Abmelden** wählen. Das Kind tippt auf seinen Namen und gibt seine PIN ein. Die Sitzung endet nach 15 Minuten oder beim Neuladen.

Nur im vertrauten Heimnetz betreiben. Namen und Tierbilder sind auf dem Anmeldebildschirm sichtbar. Eigene PINs für die App wählen und keine echten Bank-PINs verwenden. Der direkte HTTP-Zugriff ist unverschlüsselt. Für verschlüsselte Verbindungen einen HTTPS-Reverse-Proxy einsetzen. Die Datenbank und Sicherungen vertraulich behandeln.

## Entwicklung

Python 3.11 oder neuer mit Zeitzonendaten für Europe/Berlin genügt. Die lokale Entwicklungsversion lauscht auf 127.0.0.1, Port 8000.

```sh
python3 -m unittest discover -s tests -v
DATA_DIR=./data python3 mama_papa_bank/server.py
```
