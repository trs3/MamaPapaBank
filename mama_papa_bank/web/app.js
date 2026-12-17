const $ = (q) => document.querySelector(q),
  main = $("main"),
  dialog = $("dialog");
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
const money = (n) =>
  (n / 100).toLocaleString("de-DE", { style: "currency", currency: "EUR" });
const decimal = (n) => (n / 100).toFixed(2).replace(".", ",");
const esc = (s) =>
  s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
const pig = '<img src="pig.svg" alt="">';
let token = "",
  state,
  current,
  timer,
  generation = 0;
function notify(message) {
  $("#toast").textContent = message;
  clearTimeout(timer);
  timer = setTimeout(() => ($("#toast").textContent = ""), 4000);
}
async function request(action, data = {}) {
  const response = await fetch("/api/" + action, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: token },
    body: JSON.stringify(data),
  }).catch(() => {
    throw Error("Keine Verbindung zur Bank.");
  });
  const result = await response.json();
  if (response.status === 401) await start();
  if (!response.ok) throw Error(result.error);
  return result;
}
function form(title, fields, submit, save, where = dialog) {
  where.innerHTML = `<form><h2>${title}</h2>${fields}<div class="error" role="alert"></div><button>${submit}</button>${where === dialog ? '<button type="button" class="quiet">Abbrechen</button>' : ""}</form>`;
  const f = where.querySelector("form");
  if (where === dialog) {
    f.querySelector(".quiet").onclick = () => dialog.close();
    dialog.showModal();
  }
  const serial = generation;
  f.onsubmit = async (e) => {
    e.preventDefault();
    const button = f.querySelector("button");
    button.disabled = true;
    try {
      const result = await save(Object.fromEntries(new FormData(f)));
      if (serial !== generation) return;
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
const pinField = (label = "PIN", optional = false) =>
  `<label>${label}<input type="password" inputmode="numeric" name="pin" autocomplete="off" minlength="4" maxlength="10" pattern="[0-9]{4,10}" placeholder="4 bis 10 Ziffern" ${optional ? "" : "required"}></label>`;
function authenticate(action, id) {
  return async (data) => {
    if (action === "setup" && data.pin !== data.repeat)
      throw Error("Die PINs stimmen nicht überein.");
    const result = await request(action, { id, pin: data.pin });
    token = result.token;
    return request("view", { id });
  };
}
async function start() {
  generation++;
  token = "";
  state = current = null;
  dialog.close();
  dialog.innerHTML = "";
  $("#nav").innerHTML = "";
  main.innerHTML = "<p>Bank wird geöffnet …</p>";
  try {
    const { setup, children } = await request("start");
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
      b.onclick = () => {
        const id = +b.dataset.id;
        form(
          id ? "Hallo, " + esc(b.textContent) + "!" : "Elternzugang",
          pinField(id ? "Deine PIN" : "Eltern-PIN"),
          "Anmelden",
          authenticate("login", id),
        );
      };
  } catch (err) {
    main.innerHTML = "<button>Erneut versuchen</button>";
    main.firstChild.onclick = start;
    notify(err.message);
  }
}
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
const amountField = (label, name, value = "") =>
  `<label>${label}<input name="${name}" value="${value}" placeholder="0,00" inputmode="decimal" pattern="[0-9]{1,6}([.,][0-9]{1,2})?" required></label>`;
function settings() {
  const a = current;
  form(
    "Konto von " + esc(a.name),
    amountField("Taschengeld pro Woche (€)", "weekly", decimal(a.weekly)) +
      `<label>Auszahlung jeden<select name="weekday">${days.map((d, i) => `<option value="${i}" ${i === a.weekday ? "selected" : ""}>${d}</option>`).join("")}</select></label>` +
      amountField("Jahreszins (%)", "rate", decimal(a.rate)) +
      "<small>Am Monatsersten gibt es ein Zwölftel des Jahreszinses auf das Guthaben vom Vortag. Mit 0 schaltest du die jeweilige Zahlung aus.</small>" +
      pinField("Neue Kinder-PIN (optional)", true),
    "Speichern",
    (d) => request("settings", { ...d, id: a.id, weekday: +d.weekday }),
  );
}
function change(before, amount) {
  const after = before + amount;
  if (after < 0)
    return '<strong class="red">Es fehlen ' + money(-after) + ".</strong>";
  const out = amount < 0;
  const percent = (Math.abs(amount) / Math.max(before, after)) * 100;
  const label =
    percent < 1
      ? "unter 1"
      : percent > 99 && percent < 100
        ? "über 99"
        : Math.round(percent);
  return `<div class="meter ${out ? "out" : ""}"><b style="width:${percent}%"></b></div>
 <div class="split"><small>${money(before)} → ${money(after)}</small><strong>${label} % ${out ? "abgehoben" : "vom neuen Stand"}</strong></div>`;
}
function book(action) {
  const { id, balance } = current;
  const f = form(
    action + " · " + esc(current.name),
    amountField("Betrag (€)", "amount") +
      '<label>Betreff (optional)<input maxlength="80" name="subject" placeholder="Wofür?"></label><div id="preview"></div>',
    action,
    (d) => request(action, { ...d, id, balance }),
  );
  const update = () => {
    const n = Math.round(Number(f.amount.value.replace(",", ".")) * 100);
    $("#preview").innerHTML =
      n > 0 && f.amount.validity.valid
        ? change(balance, action === "Abheben" ? -n : n)
        : "Guthaben · " + money(balance);
  };
  f.amount.oninput = update;
  update();
}
const shortDate = (iso) =>
  new Date(iso + "T12:00:00").toLocaleDateString("de-DE", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
function entry(e) {
  const out = e.amount < 0;
  return `<article><div class="row"><i class="${out ? "red" : ""}">${out ? "↗" : e.kind === "Zinsen" ? "%" : e.kind === "Taschengeld" ? "★" : "↙"}</i><div><strong>${esc(e.subject || e.kind)}</strong><small>${shortDate(e.day)}${e.subject ? " · " + e.kind : ""}</small></div><b class="${out ? "red" : "green"}">${out ? "−" : "+"}${money(Math.abs(e.amount))}</b></div>${change(e.balance - e.amount, e.amount)}</article>`;
}
async function view(id) {
  const serial = ++generation;
  try {
    const data = await request("view", { id });
    if (serial === generation) render(data);
  } catch (e) {
    notify(e.message);
  }
}
function render(data) {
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
    ? `<div class="split"><h1>Elternbereich</h1><button id="new">+ Konto</button></div><div class="tabs">${accounts.map((x) => `<button class="${x.id === id ? "active" : ""}" data-id="${x.id}">${animals[x.avatar]} ${esc(x.name)}</button>`).join("")}</div>`
    : `<h1>${animals[a.avatar]} Hallo, ${esc(a.name)}!</h1>`;
  if (!a)
    main.innerHTML += `<section class="welcome">${pig}<h2>Das erste Taschengeldkonto</h2><p>Lege mit „+ Konto“ einen Namen und eine Kinder-PIN fest.</p></section>`;
  else {
    const next = new Date(data.today + "T12:00:00Z");
    next.setUTCDate(
      next.getUTCDate() + ((a.weekday - next.getUTCDay() + 8) % 7 || 7),
    );
    main.innerHTML += `<section class="hero"><div><strong>${parent ? "Kontostand" : "Dein Guthaben"}</strong><div class="balance">${money(a.balance)}</div></div>${pig}</section>
 ${parent ? '<div class="actions"><button id="in">+ Aufladen</button><button id="out">− Abheben</button><button id="settings">Einstellungen</button></div>' : ""}
 <section class="plans"><div><small>★ Taschengeld</small><strong>${a.weekly ? money(a.weekly) + " jeden " + days[a.weekday] : "Aus"}</strong>${a.weekly ? "<small>Wieder am " + shortDate(next.toISOString().slice(0, 10)) + "</small>" : ""}</div>
 <div><small>% Zinsen</small><strong>${a.rate ? decimal(a.rate) + " % pro Jahr" : "Aus"}</strong>${a.rate ? "<small>Immer am Monatsersten</small>" : ""}</div></section>
 <h2>Kontobewegungen</h2><section class="history">${entries.map(entry).join("") || "<p>Noch keine Buchungen.</p>"}</section>`;
    if (parent) {
      $("#in").onclick = () => book("Aufladen");
      $("#out").onclick = () => book("Abheben");
      $("#settings").onclick = settings;
    }
  }
  if (parent) {
    $("#new").onclick = create;
    for (const b of document.querySelectorAll(".tabs button"))
      b.onclick = () => view(+b.dataset.id);
  }
}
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
      JSON.stringify(data) !== JSON.stringify(state)
    )
      render(data);
  } catch (e) {
    notify(e.message);
  }
}, 15000);
start();
