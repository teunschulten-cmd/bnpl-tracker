// Frontend shell and dashboard. Owner: Máximo Beras-Goico.
// Amounts stay decimal strings end to end, as the API conventions require.

const API = (window.API_BASE || "").replace(/\/$/, "");
const $ = (id) => document.getElementById(id);
const today = () => new Date().toISOString().slice(0, 10);

async function api(path, body) {
  const res = await fetch(`${API}/api/${path}/`, body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error(typeof data?.detail === "string" ? data.detail : `HTTP ${res.status}`);
  return data;
}

// Builds a row with textContent only, so API data is never parsed as HTML.
function row(cells) {
  const tr = document.createElement("tr");
  for (const cell of cells) {
    const td = document.createElement("td");
    td.append(cell);
    tr.append(td);
  }
  return tr;
}

function fill(id, rows, empty, cols) {
  const el = $(id);
  el.replaceChildren(...rows);
  if (!rows.length) {
    const tr = row([empty]);
    tr.firstChild.colSpan = cols;
    el.append(tr);
  }
}

const euro = (amount) => `€${amount}`;

function showError(error) {
  $("api-status").textContent = `Error: ${error.message}`;
  $("api-status").className = "error";
}

function renderSnapshot(snap) {
  $("total").textContent = snap ? euro(snap.total_outstanding) : "–";
  $("taken-on").textContent = snap ? `(as of ${snap.taken_on})` : "";
  const pairs = (obj) => Object.entries(obj || {}).map(([k, v]) => row([k, euro(v)]));
  fill("by-provider", pairs(snap?.by_provider), "No debt", 2);
  fill("by-month", pairs(snap?.by_month), "No debt", 2);
}

function renderReminders(reminders) {
  const list = $("reminder-list");
  list.replaceChildren(...reminders.map((r) => {
    const li = document.createElement("li");
    li.className = r.status;
    li.textContent = `${r.message} (purchase ${r.purchase_id}, instalment ${r.instalment_number})`;
    return li;
  }));
  if (!reminders.length) list.textContent = "No reminders.";
}

// PUT or DELETE on /api/<path>/<id>. api() only does GET and POST on a list.
async function send(path, id, method, body) {
  const res = await fetch(`${API}/api/${path}/${id}`, body === undefined ? { method } : {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error(typeof data?.detail === "string" ? data.detail : `HTTP ${res.status}`);
  return data;
}

// Each reminder row: move it to another day (the API works out its status
// again) or delete it.
function reminderActions(r) {
  const day = document.createElement("input");
  day.type = "date";
  day.value = r.reminded_on;
  day.setAttribute("aria-label", `New day for reminder ${r.id}`);

  const move = document.createElement("button");
  move.type = "button";
  move.textContent = "Move";
  move.onclick = () => run(() => send("reminders", r.id, "PUT", { reminded_on: day.value }));

  const del = document.createElement("button");
  del.type = "button";
  del.textContent = "Delete";
  del.onclick = () => {
    if (confirm(`Delete reminder ${r.id}?`)) run(() => send("reminders", r.id, "DELETE"));
  };

  const wrap = document.createElement("div");
  wrap.className = "actions";
  wrap.append(day, move, del);
  return wrap;
}

function renderReminderTable(reminders) {
  fill("reminder-table", reminders.map((r) => {
    const tr = row([String(r.id), r.message, r.status.replace("_", " "), r.reminded_on, reminderActions(r)]);
    tr.className = r.status;
    return tr;
  }), "No reminders yet. Use Check now.", 5);
}

// One page per module, plus the dashboard. The hash picks the page, so the
// back button and links like #reminders work.
function showView() {
  const view = location.hash.slice(1) || "dashboard";
  for (const section of document.querySelectorAll("section[data-views]")) {
    section.hidden = !section.dataset.views.split(" ").includes(view);
  }
  for (const link of document.querySelectorAll("nav a")) {
    link.toggleAttribute("aria-current", link.hash === `#${view}`);
  }
}

window.addEventListener("hashchange", showView);
showView();

function instalmentCell(purchase, paid) {
  const wrap = document.createElement("div");
  for (const i of purchase.instalments) {
    const isPaid = paid.has(`${purchase.id}:${i.number}`);
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = isPaid ? "paid" : "";
    btn.disabled = isPaid;
    btn.textContent = `${i.due_date} ${euro(i.amount)}${isPaid ? " ✓" : ""}`;
    btn.title = isPaid ? "Paid" : "Mark as paid today";
    btn.onclick = () => run(() => api("schedule", {
      purchase_id: purchase.id, instalment_number: i.number, amount: i.amount, paid_on: today(),
    }));
    wrap.append(btn);
  }
  return wrap;
}

async function load() {
  const [purchases, payments, providers, fees, reminders, snapshots] = await Promise.all(
    ["purchases", "schedule", "providers", "fees", "reminders", "overview"].map((p) => api(p)),
  );
  const paid = new Set(payments.map((p) => `${p.purchase_id}:${p.instalment_number}`));

  fill("purchase-list", purchases.map((p) => row([
    String(p.id), p.merchant, p.provider, euro(p.total), instalmentCell(p, paid),
  ])), "No purchases yet", 5);
  fill("payment-list", payments.map((p) => row([
    String(p.id), String(p.purchase_id), String(p.instalment_number), euro(p.amount), p.paid_on,
  ])), "No payments yet", 5);
  fill("provider-list", providers.map((p) => row([
    p.name, String(p.instalments), String(p.interval_days), `${euro(p.fixed_fee)} (${p.late_fee_rule})`,
  ])), "No providers yet", 4);
  fill("fee-list", fees.map((f) => row([
    String(f.purchase_id), String(f.instalment_number), String(f.days_late), euro(f.amount),
  ])), "No late fees", 4);
  $("provider-names").replaceChildren(...providers.map((p) => new Option(p.name)));
  renderReminders(reminders.slice(-5).reverse());
  renderReminderTable(reminders);
  renderSnapshot(snapshots.at(-1));

  $("api-status").textContent = `Connected to ${API}`;
  $("api-status").className = "ok";
}

// Runs an action, then reloads everything so every panel stays in step.
async function run(action) {
  try {
    await action();
    await load();
  } catch (error) {
    showError(error);
  }
}

$("snapshot-btn").onclick = () => run(() => api("overview", {}));

$("reminder-form").onsubmit = (e) => {
  e.preventDefault();
  const within_days = Number(new FormData(e.target).get("within_days"));
  run(() => api("reminders", { within_days }));
};

$("purchase-form").onsubmit = (e) => {
  e.preventDefault();
  const f = Object.fromEntries(new FormData(e.target));
  run(async () => {
    await api("purchases", { ...f, count: Number(f.count), interval_days: Number(f.interval_days) });
    e.target.reset();
    e.target.purchase_date.value = today();
  });
};

$("purchase-form").purchase_date.value = today();

$("payment-form").onsubmit = (e) => {
  e.preventDefault();
  const f = Object.fromEntries(new FormData(e.target));
  run(async () => {
    await api("schedule", {
      ...f,
      purchase_id: Number(f.purchase_id),
      instalment_number: Number(f.instalment_number),
    });
    e.target.reset();
    e.target.paid_on.value = today();
  });
};

$("payment-form").paid_on.value = today();
run(() => {});
