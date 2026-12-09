// Purchases page: edit and delete a purchase. Owner: Teun Schulten.
// Uses $, API and run from app.js.

// Calls /api/purchases/{id} with PUT or DELETE. The helper api() in app.js
// only does GET and POST on the list, so this file has its own request.
async function purchaseRequest(id, method, body) {
  const res = await fetch(`${API}/api/purchases/${id}`, body === undefined ? { method } : {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error(errorDetail(data, res.status));
  return data;
}

// The API's detail is a string for 400 and 404, and a list for 422.
function errorDetail(data, status) {
  const detail = data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => `${d.loc.at(-1)}: ${d.msg}`).join("; ");
  }
  return `HTTP ${status}`;
}

// Edit form, with the same fields as the add form.
const editForm = document.createElement("form");
editForm.id = "purchase-edit-form";
editForm.className = "grid";
editForm.hidden = true;
editForm.innerHTML = `
  <label>Merchant <input name="merchant" required></label>
  <label>Provider <input name="provider" list="provider-names" required></label>
  <label>Total (€) <input name="total" inputmode="decimal" pattern="\\d+(\\.\\d{1,2})?" placeholder="100.00" required></label>
  <label>Purchase date <input name="purchase_date" type="date" required></label>
  <label>Instalments <input name="count" type="number" min="1" required></label>
  <label>Days between <input name="interval_days" type="number" min="1" required></label>
  <label>First due <input name="first_due" type="date"></label>
  <button type="submit">Save changes</button>
  <button type="button" id="purchase-edit-cancel">Cancel</button>
`;
const editTitle = document.createElement("p");
editTitle.id = "purchase-edit-title";
editTitle.hidden = true;
const purchaseTable = $("purchase-list").closest("table");
purchaseTable.before(editTitle, editForm);

let editingId = null;

function openEdit(purchase) {
  editingId = purchase.id;
  for (const name of ["merchant", "provider", "total", "purchase_date", "count", "interval_days", "first_due"]) {
    editForm.elements[name].value = purchase[name];
  }
  editTitle.textContent = `Editing purchase ${purchase.id}`;
  editTitle.hidden = false;
  editForm.hidden = false;
  editForm.elements.merchant.focus();
}

function closeEdit() {
  editingId = null;
  editForm.reset();
  editForm.hidden = true;
  editTitle.hidden = true;
}

$("purchase-edit-cancel").onclick = closeEdit;

editForm.onsubmit = (e) => {
  e.preventDefault();
  const f = Object.fromEntries(new FormData(editForm));
  const id = editingId;
  run(async () => {
    await purchaseRequest(id, "PUT", {
      ...f,
      count: Number(f.count),
      interval_days: Number(f.interval_days),
      first_due: f.first_due || null,
    });
    closeEdit();
  });
};

// Adds an Actions column with Edit and Delete to each row of the list.
// app.js rebuilds the list on every reload, so this file watches the list
// and adds the column again whenever its rows change.
let purchasesById = new Map();

let adding = false;
let again = false;

async function addPurchaseActions() {
  if (adding) {
    again = true;
    return;
  }
  adding = true;
  try {
    await addActionsColumn();
  } finally {
    adding = false;
    if (again) {
      again = false;
      addPurchaseActions().catch(showError);
    }
  }
}

async function addActionsColumn() {
  const list = $("purchase-list");
  const purchases = await api("purchases");
  purchasesById = new Map(purchases.map((p) => [String(p.id), p]));

  const headerRow = purchaseTable.tHead.rows[0];
  if (headerRow.cells.length === 5) {
    const th = document.createElement("th");
    th.textContent = "Actions";
    headerRow.append(th);
  }

  observer.disconnect();
  const rows = [...list.rows];
  if (!purchases.length && rows[0]) rows[0].cells[0].colSpan = 6;
  for (const tr of rows) {
    if (tr.cells.length !== 5) continue;
    const purchase = purchasesById.get(tr.cells[0].textContent);
    if (purchase) tr.append(actionsCell(purchase));
  }
  observer.observe(list, { childList: true });
}

function actionsCell(purchase) {
  const edit = document.createElement("button");
  edit.type = "button";
  edit.textContent = "Edit";
  edit.onclick = () => openEdit(purchase);

  const del = document.createElement("button");
  del.type = "button";
  del.textContent = "Delete";
  del.onclick = () => {
    const question = `Delete purchase ${purchase.id} (${purchase.merchant})? `
      + "Its payments, late fees and reminders are deleted too.";
    if (!confirm(question)) return;
    run(async () => {
      await purchaseRequest(purchase.id, "DELETE");
      if (editingId === purchase.id) closeEdit();
    });
  };

  const td = document.createElement("td");
  td.append(edit, del);
  return td;
}

const observer = new MutationObserver(() => addPurchaseActions().catch(showError));
addPurchaseActions().catch(showError);
