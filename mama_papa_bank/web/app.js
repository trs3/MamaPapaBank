// Die Oberfläche startet am Dateiende mit start(). Nach der Anmeldung zeichnet render()
// die Kontoansicht aus der Serverantwort. Die Buchungen selbst verwaltet server.py.
const $ = (q) => document.querySelector(q),
  main = $("main"),
  dialog = $("dialog");

// Der Server speichert die Position im jeweiligen Feld. Die Reihenfolge der Tiere
// muss stabil bleiben. Wie in Python beginnt die Woche bei 0 für Montag.
const animals = ["🦊", "🐼", "🐯", "🐨", "🐸", "🦄", "🐧", "🐰"];
const days = [
  "Montag",
  "Dienstag",
  "Mittwoch",
  "Donnerstag",
  "Freitag",
  "Samstag",
  "Sonntag",
];

// Geld kommt in Cent, Zinssätze in Hundertstelprozent. money() ergänzt das Eurozeichen,
// decimal() liefert den bearbeitbaren Wert für ein Formular.
const money = (n) =>
  (n / 100).toLocaleString("de-DE", { style: "currency", currency: "EUR", minimumFractionDigits: n % 100 ? 2 : 0 });
const decimal = (n) => (n / 100).toFixed(n % 100 ? 2 : 0).replace(".", ",");

// Namen und Gründe können Zeichen wie < enthalten. Beim Einfügen in HTML-Text
// sollen sie lesbar bleiben und keine neuen HTML-Elemente erzeugen.
const esc = (s) =>
  s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
const pig = '<img src="pig.svg" alt="">';

// token gilt nur in diesem Fenster. state enthält die letzte Kontoansicht, current
// das darin ausgewählte Kind. generation kennzeichnet die aktuelle Ansicht, damit
// eine verspätete Antwort nach einem Kontowechsel keine fremden Daten einblendet.
let token = "",
  state,
  current,
  timer,
  expiryTimer,
  expiresAt,
  generation = 0;

// Eine neue Kurzmeldung ersetzt die vorherige und bekommt eine eigene Anzeigedauer.
function notify(message) {
  $("#toast").textContent = message;
  clearTimeout(timer);
  timer = setTimeout(() => ($("#toast").textContent = ""), 4000);
}

// Alle Aktionen verwenden diese Funktion für Anfragen an die Bank. Der Server prüft pro Anfrage,
// was die angemeldete Person für das ausgewählte Konto tun darf.
async function request(action, data = {}) {
  const sentToken = token;
  const response = await fetch("/api/" + action, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: token },
    body: JSON.stringify(data),
  }).catch(() => {
    throw Error("Keine Verbindung zur Bank.");
  });
  // Nur ein erfolgreicher Kontoauszug liefert eine Datei. Fehlermeldungen kommen als JSON.
  if (response.ok && action === "statement") return response.blob();
  const result = await response.json();
  // Eine abgelaufene alte Sitzung darf eine neuere Anmeldung nicht beenden.
  if (response.status === 401 && sentToken === token) await start();
  if (!response.ok) throw Error(result.error);
  return result;
}

// Ein gemeinsames Formular für Dialoge und die erste Einrichtung. Die übergebene
// Funktion save bestimmt, was beim Bestätigen geschieht.
function form(title, fields, submit, save, where = dialog) {
  where.innerHTML = `<form><h2>${title}</h2>${fields}<div class="error" role="alert"></div><button>${submit}</button>${where === dialog ? '<button type="button" class="quiet">Abbrechen</button>' : ""}</form>`;
  const f = where.querySelector("form");
  if (where === dialog) {
    f.querySelector(".quiet").onclick = () => dialog.close();
    if (!dialog.open) dialog.showModal();
  }
  const serial = generation;
  f.onsubmit = async (e) => {
    e.preventDefault();
    const button = f.querySelector("button:not([type])");
    button.disabled = true;
    try {
      const result = await save(Object.fromEntries(new FormData(f)));
      // Bei der Kinderabhebung ersetzt der PIN-Dialog das Betragsformular. Nur das
      // noch angezeigte Formular darf die Ansicht aktualisieren und den Dialog schließen.
      if (serial !== generation || !f.isConnected) return;
      if (result) render(result);
      dialog.close();
    } catch (err) {
      f.querySelector(".error").textContent = err.message;
    } finally {
      button.disabled = false;
    }
  };
  return f;
}

// PINs bleiben Text, damit führende Nullen erhalten bleiben. Nur bei Kindern
// kann die Eingabe auf Wunsch der Eltern sichtbar sein.
const pinField = (label = "PIN", optional = false, visible = false) =>
  `<label>${label}<input type="${visible ? "text" : "password"}" inputmode="numeric" name="pin" autocomplete="off" minlength="4" maxlength="10" pattern="[0-9]{4,10}" placeholder="4 bis 10 Ziffern" ${optional ? "" : "required"}></label>`;
const childPin = (visible, label = "Gib deine PIN ein") =>
  `<div class="child-pin">${pinField(label, false, visible)}</div>`;

// Geschlossene Dialoge sollen keine eingegebenen PINs oder Einmalcodes behalten.
dialog.addEventListener("close", () => {
  if (!dialog.open) dialog.replaceChildren();
});

// Ersteinrichtung und Anmeldung liefern zuerst einen Sitzungsschlüssel.
// Damit laden wir erst im zweiten Schritt die erlaubten Kontodaten.
function authenticate(action, id) {
  const serial = generation;
  return async (data) => {
    if (action === "setup" && data.pin !== data.repeat)
      throw Error("Die PINs stimmen nicht überein.");
    const started = Date.now();
    const result = await request(action, { id, pin: data.pin });
    if (serial !== generation) return;
    token = result.token;
    expiresAt = started + 15 * 60 * 1000;
    expiryTimer = setTimeout(expireSession, expiresAt - Date.now());
    return request("view", { id });
  };
}

// Beim Ablauf verschwinden auch ein offener Dialog und die zuletzt angezeigten Beträge.
function expireSession() {
  start();
  notify("Deine Sitzung ist abgelaufen. Bitte neu anmelden.");
}

// Browser können Zeitgeber in inaktiven Fenstern anhalten. Beim Zurückkehren
// prüfen wir deshalb zusätzlich die gespeicherte Ablaufzeit.
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && token && Date.now() >= expiresAt) expireSession();
});

// Startseite für die Ersteinrichtung, nach dem Abmelden und bei Sitzungsablauf.
async function start() {
  chartObserver?.disconnect();
  chartObserver = null;
  $("#coin-rain")?.remove();
  generation++;
  clearTimeout(expiryTimer);
  token = "";
  state = current = null;
  dialog.close();
  dialog.innerHTML = "";
  $("#nav").innerHTML = "";
  main.innerHTML = "<p>Bank wird geöffnet …</p>";
  try {
    const { setup, children, version } = await request("start");
    $("#version").textContent = "MamaPapaBank · Version " + version;
    main.innerHTML = `<section class="welcome">${pig}<h1>${setup ? "Hallo, Eltern!" : "Wer bist du?"}</h1><p>${setup ? "Legt eure Eltern-PIN fest. Damit könnt ihr Konten anlegen und Geld buchen." : "Tippe auf deinen Namen und gib deine PIN ein."}</p><div id="login"></div></section>`;
    if (setup) {
      form(
        "Bank einrichten",
        pinField("Eltern-PIN") +
          pinField("PIN wiederholen").replace('name="pin"', 'name="repeat"'),
        "Los geht’s",
        authenticate("setup", 0),
        $("#login"),
      );
      return;
    }
    $("#login").innerHTML =
      `<div class="profiles">${children.map((a) => `<button data-id="${a.id}"><span>${animals[a.avatar]}</span>${esc(a.name)}</button>`).join("")}</div><button class="parent" data-id="0">Elternzugang →</button>`;
    for (const b of document.querySelectorAll("[data-id]"))
      b.onclick = async () => {
        const id = +b.dataset.id;
        let visible = false;
        if (id) {
          // Die Eltern könnten die PIN-Anzeige inzwischen auf einem anderen Gerät geändert haben.
          try {
            const latest = await request("start");
            if (!b.isConnected || dialog.open) return;
            visible = latest.children.find(a => a.id === id)?.show_pin;
          } catch (err) {
            notify(err.message);
            return;
          }
        }
        const login = form(
          id ? "Hallo, " + esc(b.textContent) + "!" : "Elternzugang",
          id ? childPin(visible) : pinField("Eltern-PIN"),
          "Anmelden",
          authenticate("login", id),
        );
        const help = document.createElement("button");
        help.type = "button";
        help.className = "text-link";
        help.textContent = "PIN vergessen?";
        help.onclick = () => {
          if (!id) return recoverParent();
          help.replaceWith("Deine Eltern können dir unter Einstellungen eine neue PIN geben.");
        };
        login.append(help);
      };
  } catch (err) {
    main.innerHTML = "<button>Erneut versuchen</button>";
    main.firstChild.onclick = start;
    notify(err.message);
  }
}

// Der Browser bekommt für den Download eine kurzlebige Adresse zur Datei im Speicher.
function saveFile(blob, name) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60000);
}

// Den Auszug nur anbieten, solange noch dieselbe Kontoseite geöffnet ist.
async function downloadStatement(event) {
  const button = event.currentTarget;
  const { id, name } = current;
  button.disabled = true;
  try {
    const pdf = await request("statement", { id });
    if (button.isConnected)
      saveFile(pdf, `Kontoauszug-${name}-${state.today}.pdf`);
  } catch (err) {
    notify(err.message);
  } finally {
    button.disabled = false;
  }
}

// Ohne Anmeldung kann ein gültiger Einmalcode die vergessene Eltern-PIN ersetzen.
function recoverParent() {
  form(
    "Eltern-PIN zurücksetzen",
    `<label>Wiederherstellungscode<input name="code" required autocomplete="off" autocapitalize="off" spellcheck="false"></label>
     <details><summary>Keinen Code zur Hand?</summary>
       <small>Bei Docker im Projektordner im Terminal ausführen</small>
       <code>docker compose exec bank python server.py recovery-code</code>
       <small>Der neue Code ersetzt den bisherigen.</small>
     </details>` +
      pinField("Neue Eltern-PIN") +
      pinField("PIN wiederholen").replace('name="pin"', 'name="repeat"'),
    "Neue PIN speichern",
    async ({code, pin, repeat}) => {
      if (pin !== repeat) throw Error("Die PINs stimmen nicht überein.");
      await request("recover", {code, pin});
      notify("Eltern-PIN geändert. Bitte neu anmelden.");
    },
  );
}

// Zum Erstellen des Codes muss die aktuelle Eltern-PIN erneut bestätigt werden.
// Der Klartext erscheint einmal im Dialog und wird beim Schließen entfernt.
function recoveryCode() {
  const f = form(
    "Wiederherstellungscode",
    "<small>Mit diesem Code kannst du eine vergessene Eltern-PIN ersetzen. Ein neuer Code macht den bisherigen ungültig.</small>" +
      pinField("Aktuelle Eltern-PIN"),
    "Neuen Code erstellen",
    async ({pin}) => {
      const {code} = await request("recovery_code", {pin});
      if (!f.isConnected || !dialog.open) return;
      dialog.innerHTML = `<form method="dialog"><h2>Dein Wiederherstellungscode</h2>
        <small>Speichere ihn jetzt an einem sicheren Ort. Wer den Code hat, kann die Eltern-PIN zurücksetzen. Er wird nur einmal angezeigt und gilt für eine Rücksetzung.</small>
        <code></code><button>Schließen</button></form>`;
      dialog.querySelector("code").textContent = code;
      dialog.querySelector("button").focus();
    },
  );
}

// Beim Import prüft der Browser Größe und Dateiformat. Der Server prüft anschließend
// die Prüfsumme, alle Konten und jede einzelne Buchung.
function backups() {
  const f = form(
    "Datensicherung",
    `<small>Alle Kinderkonten mit Buchungen und Einstellungen. Bewahre die unverschlüsselte Datei sicher auf.</small>
    <button id="download" type="button">Backup herunterladen</button>
    <label>Backup wiederherstellen<input type="file" accept=".json,application/json" name="backup" required></label>
    <label class="check"><input type="checkbox" required>Alle aktuellen Kinderkonten und Buchungen durch die Sicherung ersetzen. Die Eltern-PIN bleibt erhalten.</label>`,
    "Wiederherstellen",
    async ({backup}) => {
      if (backup.size > 16 * 1024 * 1024) throw Error("Die Datei ist größer als 16 MB.");
      const raw = await backup.text();
      let data;
      try {
        data = JSON.parse(raw);
      } catch {
        throw Error("Bitte eine gültige JSON-Sicherung auswählen.");
      }
      if (!data?.payload || !data.checksum) throw Error("Keine MamaPapaBank-Sicherung.");
      if (!confirm("Alle aktuellen Kinderkonten und Buchungen ersetzen? Das lässt sich ohne eigenes Backup nicht rückgängig machen.")) throw Error("Wiederherstellung abgebrochen.");
      const result = await request("restore", {payload:data.payload, checksum:data.checksum});
      notify("Sicherung wiederhergestellt.");
      return result;
    },
  );
  enableBackup(f);
}

// Dieselbe vollständige Sicherung ist auch vor dem Löschen eines Kindes verfügbar.
function enableBackup(f) {
  const download = f.querySelector("#download");
  download.onclick = async () => {
    download.disabled = true;
    try {
      const data = await request("backup");
      if (!f.isConnected || !dialog.open) return;
      saveFile(new Blob([JSON.stringify(data)], {type:"application/json"}),
        "MamaPapaBank-" + new Date().toISOString().replaceAll(":", "-") + ".json");
    } catch (err) {
      f.querySelector(".error").textContent = err.message;
    } finally {
      download.disabled = false;
    }
  };
}

// Das gewählte Tier geht als Nummer an den Server. Die Kinder-PIN bleibt eine Zeichenfolge.
function create() {
  form(
    "Kinderkonto anlegen",
    `<label>Name<input name="name" maxlength="24" required placeholder="Vorname"></label>
 <fieldset><legend>Kontobild</legend>${animals.map((a, i) => `<label><input type="radio" name="avatar" value="${i}" ${i ? "" : "checked"}><span>${a}</span></label>`).join("")}</fieldset>` +
      pinField("Kinder-PIN"),
    "Konto anlegen",
    (d) => request("create", { ...d, avatar: +d.avatar }),
  );
}

// Das Dezimalfeld erlaubt Komma und Punkt. Die endgültige Prüfung erfolgt auf dem Server.
const amountField = (label, name, value = "") =>
  `<label>${label}<input name="${name}" value="${value}" placeholder="0,00" inputmode="decimal" pattern="[0-9]{1,6}([.,][0-9]{1,2})?" required></label>`;

// Die Einstellungen gelten für das beim Öffnen ausgewählte Kind. Ein leeres
// PIN-Feld lässt die bisherige PIN unverändert.
function settings() {
  const a = current;
  const f = form(
    "Konto von " + esc(a.name),
    amountField("Taschengeld pro Woche (€)", "weekly", decimal(a.weekly)) +
      `<label>Auszahlung jeden<select name="weekday">${days.map((d, i) => `<option value="${i}" ${i === a.weekday ? "selected" : ""}>${d}</option>`).join("")}</select></label>` +
      amountField("Jahreszins (%)", "rate", decimal(a.rate)) +
      "<small>Am Monatsersten gibt es ein Zwölftel des Jahreszinses auf das Guthaben vom Vortag. Mit 0 schaltest du die jeweilige Zahlung aus.</small>" +
      pinField("Neue Kinder-PIN (optional)", true) +
      `<label class="check"><input type="checkbox" name="show_pin" ${a.show_pin ? "checked" : ""}>Kinder-PIN beim Anmelden und Abheben anzeigen</label>`,
    "Speichern",
    (d) => request("settings", { ...d, id: a.id, weekday: +d.weekday, show_pin: !!d.show_pin }),
  );
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "text-link red";
  remove.textContent = "Konto löschen";
  remove.onclick = () => deleteAccount(a);
  f.append(remove);
}

// Name und Kontostand werden mitgeschickt, damit der Server eine inzwischen
// veraltete Bestätigung erkennen kann.
function deleteAccount({id, name, balance}) {
  const f = form(
    `Konto von ${esc(name)} löschen?`,
    `<strong>Guthaben: ${money(balance)}</strong>
     <small>Das Konto, alle Buchungen und Auszahlungsanfragen werden gelöscht. Ohne Backup lässt sich das nicht rückgängig machen.</small>
     <button id="download" type="button">Backup herunterladen</button>` +
      pinField("Eltern-PIN") +
      '<label class="check"><input type="checkbox" required>Ich möchte dieses Kinderkonto endgültig löschen.</label>',
    "Endgültig löschen",
    async ({pin}) => {
      const result = await request("delete", {id, name, balance, pin});
      notify("Kinderkonto gelöscht.");
      return result;
    },
  );
  f.querySelector("button:not([type])").className = "danger";
  enableBackup(f);
}

// Sehr kleine Anteile sollen weder wie null noch wie der gesamte Betrag aussehen.
function percentLabel(percent) {
  if (percent === 0) return "0";
  if (percent < 1) return "unter 1";
  if (percent > 99 && percent < 100) return "über 99";
  return Math.round(percent);
}

// Die Bezugsgröße ist der höhere Kontostand. Bei einer Abhebung von 5 € aus 20 €
// zeigen wir 25 % des alten Guthabens. Bei einer Einzahlung von 5 € auf 15 €
// zeigen wir 25 % des neuen Guthabens.
function change(before, amount, caption = "") {
  const after = before + amount;
  if (after < 0)
    return '<strong class="red">Es fehlen ' + money(-after) + ".</strong>";
  const out = amount < 0;
  const percent = (Math.abs(amount) / Math.max(before, after)) * 100;
  const label = percentLabel(percent);
  return `<div class="equation"><span>${money(before)}</span>
    <span class="${out ? "red" : "green"}">${out ? "−" : "+"} ${money(Math.abs(amount))}</span>
    <span>= ${money(after)}</span></div>
    <div class="meter ${out ? "out" : ""}"><b style="width:${percent}%"></b></div>
    <div class="meter-caption">${caption ? `<small>${esc(caption)}</small>` : ""}
      <small>${label} % ${out ? "abgehoben" : "vom neuen Stand"}</small>
    </div>`;
}

// Die Vorschau entsteht einmal pro Dialog. Bei jeder Eingabe passen wir die Zahlen
// und die Balkenbreite an, ohne das Formular neu aufzubauen.
function withdrawalPreview(preview, balance) {
  preview.innerHTML = `<div class="equation">
    <span>${money(balance)}</span><span class="red">− <b></b></span><span>= <b></b></span>
    </div><div class="meter out"><b></b></div><small></small>`;
  const [amount, result] = preview.querySelectorAll(".equation b");
  const startingBalance = preview.querySelector(".equation span");
  const bar = preview.querySelector(".meter b");
  const note = preview.querySelector("small");
  let shown = 0;
  let frame;
  return (target) => {
    // Bei schnellem Tippen vom gerade sichtbaren Zwischenwert weiterzählen.
    cancelAnimationFrame(frame);
    preview.setAttribute("aria-live", "off");
    const from = shown;
    const start = performance.now();
    const excess = target > balance;
    note.classList.toggle("red", excess);
    note.textContent = excess ? `Es fehlen ${money(target - balance)}.` : "";
    result.classList.toggle("red", excess);
    function draw(now) {
      if (!preview.isConnected) return;
      // t läuft in 360 Millisekunden von 0 bis 1. Die dritte Potenz bremst die Bewegung
      // zum Ende hin ab. Bei reduzierter Bewegung gilt sofort der Endwert.
      const t = reducedMotion.matches || from === target ? 1 :
        Math.min(1, Math.max(0, (now - start) / 360));
      shown = Math.round(from + (target - from) * (1 - (1 - t) ** 3));
      // Während der Bewegung rechnen wir die Anzeige mit ganzen Euro. Im letzten Bild
      // stehen wieder die genauen Centbeträge. Die Eingabe selbst bleibt unverändert.
      const displayed = t < 1 ? Math.round(shown / 100) * 100 : shown;
      const total = t < 1 ? Math.round(balance / 100) * 100 : balance;
      startingBalance.textContent = money(total);
      amount.textContent = money(displayed);
      result.textContent = target ? money(total - displayed) : "";
      // Auch bei zu wenig Guthaben darf der rote Anteil höchstens den ganzen Balken füllen.
      const fraction = balance ? Math.min(1, shown / balance) : Number(shown > 0);
      bar.style.width = fraction * 100 + "%";
      if (!excess && target) {
        note.textContent = `${percentLabel(fraction * 100)} % vom Guthaben`;
      }
      if (t === 1) preview.setAttribute("aria-live", "polite");
      if (t < 1) frame = requestAnimationFrame(draw);
    }
    draw(start);
  };
}

// Eltern buchen direkt. Kinder bestätigen zunächst nur eine Anfrage mit ihrer PIN.
// Der Server kennt den Stand aus der Vorschau und prüft ihn vor dem Speichern.
function book(action) {
  const { id, balance } = current;
  const child = !state.parent;
  const withdrawing = action === "Abheben";
  const cents = (value) => Math.round(Number(value.replace(",", ".")) * 100);
  const f = form(
    action + " · " + esc(current.name),
    amountField("Betrag (€)", "amount") +
      `<div id="preview" aria-live="polite"></div><label>${withdrawing ? "Grund" : "Betreff (optional)"}<input ${withdrawing ? "required" : ""} maxlength="80" name="subject" placeholder="Wofür?"></label>`,
    action,
    async (d) => {
      d.subject = d.subject.trim();
      if (withdrawing && !d.subject) throw Error("Bitte gib einen Grund ein.");
      if (!child) return request(action, { ...d, id, balance });
      const amount = cents(d.amount);
      if (!amount) throw Error("Gib einen Betrag über 0 € ein.");
      if (amount > balance) throw Error("Dein Guthaben reicht nicht aus.");
      // Vor dem zweiten Schritt die aktuelle PIN-Sichtbarkeit und das Guthaben nachladen.
      const latest = await request("view", { id });
      if (!f.isConnected || !dialog.open) return;
      const account = latest.accounts[0];
      if (account.balance !== balance)
        throw Error("Dein Guthaben hat sich geändert. Öffne das Konto erneut.");
      const confirmPin = form(
        `Du möchtest <span class="red">${money(amount)}</span> für <span class="blue">${esc(d.subject)}</span> abheben.`,
        childPin(account.show_pin, "Bitte gib deine Pin ein."),
        "Anfrage senden",
        ({ pin }) => request("withdraw", { ...d, id, balance, pin }),
      );
      confirmPin.elements.pin.focus();
    },
  );
  const preview = f.querySelector("#preview");
  const animate = withdrawing ? withdrawalPreview(preview, balance) : null;
  const update = () => {
    const n = cents(f.amount.value);
    const valid = n > 0 && f.amount.validity.valid;
    if (withdrawing) animate(valid ? n : 0);
    else preview.innerHTML = valid ? change(balance, n) : "Guthaben · " + money(balance);
  };
  f.amount.oninput = update;
  // Schon vor der ersten Eingabe sollen Rechnung und Balken im Dialog stehen.
  update();
}

// Ein Buchungstag hat keine Uhrzeit. Lokaler Mittag vermeidet eine Verschiebung
// auf den Vortag, die bei der Umrechnung von UTC-Mitternacht auftreten könnte.
const shortDate = (iso) =>
  new Date(iso + "T12:00:00").toLocaleDateString("de-DE", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });

// Aus der gespeicherten Buchungsart wird unter dem Balken ein kurzer Satz.
const bookingVerbs = {
  Abheben: "abgehoben",
  Aufladen: "eingezahlt",
  Taschengeld: "Taschengeld erhalten",
  Zinsen: "Zinsen erhalten",
};

// Der Browser klappt die Details selbst auf. Der Stand davor ergibt sich aus
// dem Stand danach abzüglich des Betrags mit seinem Vorzeichen.
function entry(e) {
  const out = e.amount < 0;
  const caption = `Am ${shortDate(e.day)} ${bookingVerbs[e.kind]}.`;
  const color = out ? "red" : "green";
  return `<details>
    <summary class="row"><i class="sign ${color}" role="img" aria-label="${out ? "Minus" : "Plus"}"></i>
      <span><strong>${esc(e.subject || e.kind)}</strong></span>
      <b class="${color}">${money(Math.abs(e.amount))}</b>
    </summary>
    <div class="detail">${change(e.balance - e.amount, e.amount, caption)}</div>
  </details>`;
}

// Beim schnellen Wechsel zwischen Kindern zählt nur die zuletzt gewählte Ansicht.
async function view(id) {
  const serial = ++generation;
  try {
    const data = await request("view", { id });
    if (serial === generation) render(data);
  } catch (e) {
    notify(e.message);
  }
}

// Eltern sehen die offenen Anfragen. Kinder können ihre Anfrage zurückziehen,
// die Eltern am Gerät bestätigen lassen oder eine Ablehnung quittieren.
function withdrawalCards(data) {
  const { parent, withdrawals, id } = data;
  return withdrawals.filter(w => w.owner === id).map(w => {
    const status = parent ? "Auszahlung angefragt" :
      w.rejected ? "Abgelehnt" : "Wartet auf Freigabe";
    return `<section class="withdrawal">
      <small>${status} · ${shortDate(w.day)}</small>
      <strong>${money(w.amount)}</strong>
      ${w.subject ? `<div class="reason">${esc(w.subject)}</div>` : ""}
      ${parent ? `<div class="decisions">
        <button data-action="approve" data-key="${w.id}">Freigeben</button>
        <button data-action="reject" data-key="${w.id}">Ablehnen</button></div>` :
        w.rejected ? `<button class="quiet" data-action="dismiss" data-key="${w.id}">Verstanden</button>` :
        `<div class="decisions"><button data-action="approve_here" data-key="${w.id}">Hier freigeben</button>
          <button data-action="cancel_withdrawal" data-key="${w.id}">Anfrage löschen</button></div>`}
    </section>`;
  }).join("");
}

// Jede Schaltfläche trägt die Nummer der betroffenen Anfrage. Der Server prüft,
// ob sie noch offen ist und zum angegebenen Konto gehört.
async function decide(event) {
  const button = event.currentTarget;
  const {action, key} = button.dataset;
  const id = current.id;
  const w = state.withdrawals.find(item => item.id === Number(key));
  if (action === "cancel_withdrawal") {
    form(
      "Anfrage löschen?",
      `<div class="reason">${money(w.amount)}${w.subject ? " für " + esc(w.subject) : ""}</div>
       <small>Dein Guthaben bleibt gleich.</small>`,
      "Ja, Anfrage löschen",
      async () => {
        const result = await request(action, { id, withdrawal: w.id });
        notify("Anfrage gelöscht.");
        return result;
      },
    );
    return;
  }
  // Die Eltern-PIN gilt nur für diese Auszahlung. Der Sitzungsschlüssel bleibt der des Kindes.
  if (action === "approve_here") {
    const approval = form(
      "Elternfreigabe für " + esc(current.name),
      `<div class="reason"><strong class="red">${money(w.amount)}</strong> für <strong class="blue">${esc(w.subject)}</strong></div>` +
        pinField("Eltern-PIN"),
      money(w.amount) + " freigeben",
      async ({pin}) => {
        approval.elements.pin.value = "";
        const result = await request(action, { id, withdrawal: w.id, pin });
        notify("Auszahlung freigegeben.");
        return result;
      },
    );
    approval.elements.pin.focus();
    return;
  }
  const serial = generation;
  button.disabled = true;
  try {
    const result = await request(action, { id, withdrawal: Number(key) });
    if (serial === generation) render(result);
  } catch (err) {
    notify(err.message);
  } finally {
    button.disabled = false;
  }
}

// Diese Systemeinstellung gilt sowohl für die Vorschau als auch für die Münzen.
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

// Beide Münzeffekte verwenden dieselbe Ebene. Sie ist rein dekorativ und lässt Klicks durch.
function coinLayer() {
  $("#coin-rain")?.remove();
  const layer = document.createElement("div");
  layer.id = "coin-rain";
  layer.setAttribute("aria-hidden", "true");
  document.body.append(layer);
  return layer;
}

// Bei einem höheren Guthaben regnen Kopien der Logo-Münze von oben herab.
// Unterschiedliche Startzeiten, Größen und Drehwinkel verteilen sie über den Bildschirm.
function rainCoins() {
  const layer = coinLayer();
  const count = Math.min(72, Math.ceil(innerWidth / 16));
  for (let i = 0; i < count; i++) {
    const coin = $(".brand i").cloneNode(true);
    layer.append(coin);
    const scale = 0.6 + Math.random() * 0.7;
    const duration = 2300 - scale * 580 + Math.random() * 300;
    const delay = Math.random() * 1250;
    const drift = (Math.random() - 0.5) * 130;
    const tilt = Math.random() * 90 - 45;
    const spin = Math.random() < 0.5 ? -270 : 270;
    coin.style.left = ((i + Math.random()) / count) * 100 + "%";
    coin.animate([
      { opacity: 1, transform: `translate(0, -60px) scale(${scale}) rotate(${tilt}deg)` },
      { opacity: 1, transform: `translate(${drift}px, calc(100dvh + 60px)) scale(${scale}) rotate(${tilt + spin}deg)` },
    ], { duration, delay, easing: "cubic-bezier(.4,.1,.8,.55)" });
  }
  setTimeout(() => layer.remove(), 3900);
}

// Der Schlitz liegt in pig.svg ungefähr bei (105, 61). Die Zeichnung misst 240 × 185.
// Je nach Platz sitzt sie mittig oder rechts unten. Wir rechnen ihre Koordinaten
// in Bildschirmpositionen um, damit die Münzen genau am Schwein starten.
function pigSlot() {
  const img = $(".hero img, .child-summary img");
  const box = img.getBoundingClientRect();
  const scale = Math.min(box.width / 240, box.height / 185);
  const anchor = getComputedStyle(img).objectPosition === "100% 100%" ? 1 : 0.5;
  return {
    x: box.left + (box.width - 240 * scale) * anchor + 105 * scale,
    y: box.top + (box.height - 185 * scale) * anchor + 61 * scale,
  };
}

// Bei einer Ausgabe fliegen zehn Münzen zeitlich versetzt aus dem Schlitz nach oben.
function spendCoins() {
  const { x, y } = pigSlot();
  const layer = coinLayer();
  for (let i = 0; i < 10; i++) {
    const coin = $(".brand i").cloneNode(true);
    const dx = (i / 9 - 0.5) * 220 + Math.random() * 20 - 10;
    const dy = -Math.min(240, y - 28) * (0.5 + Math.random() * 0.5);
    const end = `translate(${dx}px, ${dy}px)`;
    const spin = dx > 0 ? 160 : -160;
    // Die Faktoren 0, 7, 4, 1, … staffeln die Starts, damit benachbarte Münzen zeitversetzt fliegen.
    const delay = (i * 7 % 10) * 105;
    const duration = 700 + Math.random() * 300;
    coin.style.left = x + "px";
    coin.style.top = y + "px";
    layer.append(coin);
    coin.animate([
      { transform: "translate(0, 0) rotate(0deg) scale(0.15)", opacity: 0 },
      { transform: `translate(${dx * .23}px, ${dy * .4}px) rotate(${spin * .25}deg) scale(.8)`, opacity: 1, offset: .23 },
      { transform: `${end} rotate(${spin}deg) scale(1)`, opacity: 1, offset: .88 },
      { transform: `${end} rotate(${spin}deg) scale(0)`, opacity: 0 },
    ], { duration, delay, easing: "ease-out" });
    // Am Ziel jeder Münze bilden sechs Funken im Abstand von 60 Grad einen Kreis.
    for (let j = 0; j < 6; j++) {
      const spark = document.createElement("span");
      spark.style.left = x + dx + "px";
      spark.style.top = y + dy + "px";
      layer.append(spark);
      spark.animate([0, 1].map(t => ({
        transform: `rotate(${j * 60 + i * 13}deg) translateY(${8 + 22 * t}px) scale(${1 - t})`,
        opacity: 1 - t,
      })), { duration: 330, delay: delay + duration * .76, easing: "ease-out" });
    }
  }
  setTimeout(() => layer.remove(), 2400);
}

// Zuerst den Kontostand animieren. Erst wenn der Endbetrag erreicht ist,
// entscheidet das Vorzeichen der Änderung über die Flugrichtung der Münzen.
function countBalance(label, from, to) {
  const delta = to - from;
  const duration = Math.min(1550, 680 + Math.sqrt(Math.abs(delta)) * 9);
  const start = performance.now();
  function frame(now) {
    // Ein Kontowechsel entfernt das alte Zahlenfeld und beendet damit diese Animation.
    if (!label.isConnected) return;
    const t = Math.min(1, Math.max(0, (now - start) / duration));
    if (reducedMotion.matches || document.hidden || dialog.open) {
      label.textContent = money(to);
      return;
    }
    if (t < 1) {
      const steps = Math.floor(Math.abs(delta) * (1 - (1 - t) ** 2));
      label.textContent = money(from + Math.sign(delta) * steps);
      requestAnimationFrame(frame);
      return;
    }
    label.textContent = money(to);
    if (delta > 0) rainCoins();
    else spendCoins();
  }
  requestAnimationFrame(frame);
}

// Mehrere Geräte können dieselbe Änderung sehen. Der Server bestätigt pro Rolle
// nur einer Ansicht, dass sie die Animation abspielen darf.
async function showChange() {
  if (!state?.change || document.hidden || dialog.open) return;
  const snapshot = state;
  const { previous, entry } = snapshot.change;
  const label = $(".balance");
  const target = current.balance;
  try {
    const { claimed } = await request("claim_change", { id: snapshot.id, entry });
    snapshot.change = null;
    if (state !== snapshot) return;
    if (claimed && previous !== target && !reducedMotion.matches)
      countBalance(label, previous, target);
    else label.textContent = money(target);
  } catch {
    label.textContent = money(target);
  }
}

// Während eines Dialogs oder bei verdeckter Seite auf eine sichtbare Kontoansicht warten.
document.addEventListener("visibilitychange", showChange);
dialog.addEventListener("close", showChange);

// Vom Berliner Buchungstag aus 30 Kalendertage zurückverfolgen. UTC dient hier
// nur zum Zählen der Tage, damit Sommerzeit und Gerätezeitzone nichts verschieben.
function dailyBalances(entries, today) {
  const end = Date.parse(today);
  const date = new Intl.DateTimeFormat("de-DE", {
    day: "numeric", month: "short", timeZone: "UTC",
  });
  // Der Server liefert die neueste Buchung zuerst. Wir gehen von der ältesten
  // aus und übernehmen an jedem Tag den letzten Stand, auch über Buchungspausen.
  let index = entries.length - 1;
  let balance = 0;
  return Array.from({ length: 30 }, (_, i) => {
    const day = new Date(end - (29 - i) * 86400000);
    const iso = day.toISOString().slice(0, 10);
    while (index >= 0 && entries[index].day <= iso) {
      balance = entries[index--].balance;
    }
    return { label: date.format(day), balance };
  });
}

// Das Diagramm wird erst beim Öffnen berechnet. Der Beobachter passt die Kurve
// auch dann an, wenn das Handy vom Hochformat ins Querformat wechselt.
let chartObserver;
function setupChart(data, open) {
  const toggle = $("#chart-toggle");
  const panel = $("#balance-chart");
  const svg = panel.querySelector("svg");
  let points;
  let selected = null;

  function draw() {
    const width = svg.clientWidth;
    const height = svg.clientHeight;
    if (!width || !points) return;
    const values = points.map(p => p.balance);
    const low = Math.min(...values);
    const range = Math.max(...values) - low;
    const x = i => 10 + (width - 20) * i / 29;
    // Bei konstantem Guthaben zeichnen wir eine waagerechte Linie in der Mitte.
    const y = i => height - 34 - (height - 80) * (range ? (values[i] - low) / range : 0.5);

    // Die Kontrollpunkte liegen auf Höhe der beiden Tagesstände. So bleibt
    // der Übergang weich, ohne höhere oder tiefere Zwischenstände vorzutäuschen.
    let path = `M10 ${y(0)}`;
    for (let i = 1; i < points.length; i++) {
      const mid = (x(i - 1) + x(i)) / 2;
      path += ` C${mid} ${y(i - 1)} ${mid} ${y(i)} ${x(i)} ${y(i)}`;
    }
    const day = selected ?? 29;
    const label = points[day].label + " · " + money(values[day]);
    svg.setAttribute("aria-valuenow", day);
    svg.setAttribute("aria-valuetext", label);
    svg.innerHTML = `
      <defs><linearGradient id="mint-fill" x1="0" y1="0" x2="0" y2="1">
        <stop stop-color="#7ce7bf" stop-opacity=".66"/>
        <stop offset="1" stop-color="#b0f3db" stop-opacity=".07"/>
      </linearGradient></defs>
      <path d="${path} V${height - 25} H10 Z" fill="url(#mint-fill)"/>
      <path d="${path}" stroke="#087157" stroke-width="3.5" stroke-linecap="round" fill="none"/>
      <circle cx="10" cy="${y(0)}" r="4.5" fill="white" stroke="#087157" stroke-width="2.5"/>
      <circle cx="${x(29)}" cy="${y(29)}" r="7" stroke="#1b2840" stroke-width="2.5" fill="#ffdc72"/>
      <text x="6" y="${height - 6}">${points[0].label}</text>
      <text x="${x(14)}" y="${height - 6}" text-anchor="middle">${points[14].label}</text>
      <text x="${width - 6}" y="${height - 6}" text-anchor="end">Heute</text>`;
    if (selected === null) return;

    // Das gelbe Schild bleibt auch am ersten und letzten Tag innerhalb der Karte.
    const size = Math.min(width - 4, Math.max(130, label.length * 9 + 12));
    const center = Math.max(size / 2 + 2, Math.min(width - size / 2 - 2, x(day)));
    svg.innerHTML += `
      <path d="M${x(day)} ${y(day)} V${height - 25}" stroke="#526078" stroke-dasharray="3 4"/>
      <circle cx="${x(day)}" cy="${y(day)}" r="6" stroke="#1b2840" stroke-width="2" fill="#ffdc72"/>
      <rect x="${center - size / 2}" y="${y(day) - 40}" width="${size}" height="28" rx="10"
            fill="#ffdc72" stroke="#1b2840" stroke-width="1.5"/>
      <text class="tip" y="${y(day) - 21}" x="${center}" text-anchor="middle">${label}</text>`;
  }

  function select(index) {
    const next = index === null ? null : Math.max(0, Math.min(29, index));
    if (next === selected) return;
    selected = next;
    draw();
  }
  svg.onpointerdown = svg.onpointermove = event => {
    const offset = event.clientX - svg.getBoundingClientRect().left - 10;
    select(Math.round(offset * 29 / (svg.clientWidth - 20)));
  };
  svg.onpointerleave = event => {
    if (event.pointerType === "mouse") select(null);
  };
  svg.onblur = () => select(null);
  svg.onkeydown = event => {
    const i = selected ?? 29;
    const keys = { ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: 29, Escape: null };
    if (!Object.hasOwn(keys, event.key)) return;
    event.preventDefault();
    select(keys[event.key]);
  };

  function setOpen(visible) {
    panel.hidden = !visible;
    toggle.setAttribute("aria-expanded", String(visible));
    if (visible) {
      points = dailyBalances(data.entries, data.today);
      chartObserver = new ResizeObserver(draw);
      chartObserver.observe(svg);
      draw();
    } else {
      chartObserver?.disconnect();
      chartObserver = null;
      selected = null;
    }
  }
  toggle.onclick = () => setOpen(panel.hidden);
  setOpen(open);
}

// Die Elternansicht bietet Kontowechsel und Verwaltung. Die Kinderansicht zeigt
// das eigene Guthaben. Beide verwenden dieselben Buchungsdetails und denselben PDF-Export.
function render(data) {
  // Beim Aktualisieren desselben Kontos bleibt die Kurve offen. Ein anderes
  // Konto startet immer mit zugeklapptem Diagramm.
  const keepChart = state?.id === data.id && $("#chart-toggle")?.getAttribute("aria-expanded") === "true";
  chartObserver?.disconnect();
  chartObserver = null;
  if (state?.id !== data.id || data.change) $("#coin-rain")?.remove();
  state = data;
  const { parent, accounts, entries, id } = data;
  const a = (current = accounts.find((a) => a.id === id));
  $("#nav").innerHTML = `<button class="quiet">Abmelden ↗</button>`;
  $("#nav button").onclick = async () => {
    const pending = request("logout").catch(() => {});
    await start();
    await pending;
  };
  main.innerHTML = parent
    ? `<div class="split"><h1>Elternbereich</h1><button id="new">+ Konto</button></div><div class="parent-tools"><button class="quiet" id="backup">Backup &amp; Wiederherstellung</button><button class="text-link" id="recovery">Wiederherstellungscode</button></div><div class="tabs">${accounts.map((x) => `<button class="${x.id === id ? "active" : ""}" data-id="${x.id}">${animals[x.avatar]} ${esc(x.name)}${data.withdrawals.some(w => w.owner === x.id) ? ' <span class="badge">Anfrage</span>' : ""}</button>`).join("")}</div>`
    : `<h1>${animals[a.avatar]} Hallo, ${esc(a.name)}!</h1>`;
  if (!a)
    main.innerHTML += `<section class="welcome">${pig}<h2>Das erste Taschengeldkonto</h2><p>Lege mit „+ Konto“ einen Namen und eine Kinder-PIN fest.</p></section>`;
  else {
    const outButton = `<button id="out" class="${parent ? "" : "child-out"}">Geld abheben <i class="sign red" aria-hidden="true"></i></button>`;
    const allowance = `<div><b>★ Taschengeld</b>
      <strong>${a.weekly ? "+" + money(a.weekly) : "Aus"}</strong>
      ${a.weekly ? `<b>Jeden ${days[a.weekday]}</b>` : ""}</div>`;
    if (parent) {
      main.innerHTML += `<section class="hero"><div><strong>Kontostand</strong><div class="balance">${money(a.balance)}</div></div>${pig}</section>
        <div class="actions"><button id="in">+ Aufladen</button>${outButton}<button id="settings">Einstellungen</button></div>
        ${withdrawalCards(data)}
        <section class="plans">${allowance}
          <div><b>% Zinsen</b><strong>${a.rate ? decimal(a.rate) + " %" : "Aus"}</strong>
            ${a.rate ? "<b>Pro Jahr</b><small>Immer am Monatsersten</small>" : ""}</div>
        </section>`;
    } else {
      // Kinder sehen die Summe der tatsächlich gebuchten Zinsen. Eine spätere Änderung
      // des Jahreszinses verändert diese Summe nicht rückwirkend.
      const interest = entries.reduce(
        (sum, entry) => entry.kind === "Zinsen" ? sum + entry.amount : sum, 0,
      );
      main.innerHTML += `<section class="plans child-summary">
          <div><b>Dein Guthaben</b><strong class="balance">${money(a.balance)}</strong>${pig}</div>
          ${allowance}
        </section>
        <p class="interest">Bis jetzt hast du <strong class="green">+${money(interest)}</strong> Zinsen auf dein Geld bekommen.</p>
        ${outButton}
        ${withdrawalCards(data)}`;
    }
    main.innerHTML += `
      <div class="split history-title">
        <h2>Kontobewegungen</h2>
        <div class="history-tools">
          <button id="chart-toggle" aria-controls="balance-chart" aria-expanded="false">Kontoverlauf</button>
          <button id="statement">↓ Kontoauszug (PDF)</button>
        </div>
      </div>
      <section id="balance-chart" hidden>
        <div class="split"><h2>Kontoverlauf</h2><small>Letzte 30 Tage</small></div>
        <svg tabindex="0" role="slider" aria-label="Tagesguthaben" aria-valuemin="0" aria-valuemax="29"></svg>
      </section>
      <section class="history">${entries.map(entry).join("") || "<p>Noch keine Buchungen.</p>"}</section>`;
    // Erst jetzt sind alle Schaltflächen im fertigen HTML vorhanden. Ein erneutes
    // Setzen von innerHTML würde die Klickfunktionen wieder entfernen.
    $("#out").onclick = () => book("Abheben");
    for (const button of main.querySelectorAll("[data-action]"))
      button.onclick = decide;
    $("#statement").onclick = downloadStatement;
    setupChart(data, keepChart);
    if (parent) {
      $("#in").onclick = () => book("Aufladen");
      $("#settings").onclick = settings;
    }
  }
  if (parent) {
    $("#backup").onclick = backups;
    $("#recovery").onclick = recoveryCode;
    $("#new").onclick = create;
    for (const b of document.querySelectorAll(".tabs button"))
      b.onclick = () => view(+b.dataset.id);
  }
  // Während der Server die Animation bestätigt, bleibt der bisherige Stand sichtbar.
  if (a && data.change && !reducedMotion.matches)
    $(".balance").textContent = money(data.change.previous);
  showChange();
}

// Alle 15 Sekunden prüfen wir, ob sich das Konto auf einem anderen Gerät
// oder durch automatische Buchungen geändert hat. Eine ältere Antwort darf weder ein neues Konto noch einen Dialog überschreiben.
setInterval(async () => {
  if (!current || dialog.open || document.hidden) return;
  const serial = generation,
    previous = state;
  try {
    const data = await request("view", { id: current.id });
    if (
      serial === generation &&
      previous === state &&
      !dialog.open &&
      (data.change || JSON.stringify(data) !== JSON.stringify(state))
    )
      render(data);
  } catch (e) {
    notify(e.message);
  }
}, 15000);

// Beim Laden zuerst klären, ob die Bank bereits eingerichtet ist.
start();
