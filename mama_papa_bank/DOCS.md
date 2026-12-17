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

