// Schedule page: edit and delete a payment. Owner: Justin Van Vuren.
// Uses $, API, api, run and showError from app.js. Everything is inside one
// function, so its names can't clash with purchases.js or fees.js.
(() => {
  // Calls /api/schedule/{id} with PUT or DELETE. The helper api() in app.js
  // only does GET and POST on the list, so this file has its own request.
  async function paymentRequest(id, method, body) {
    const res = await fetch(`${API}/api/schedule/${id}`, body === undefined ? { method } : {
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

  // Edit form, with the same fields as the add form. Its markup is fixed text
  // written here, never data from the API.
  const paymentTable = $("payment-list").closest("table");
  const editForm = document.createElement("form");
  editForm.className = "grid";
  editForm.hidden = true;
  editForm.innerHTML = `
    <label>Purchase # <input name="purchase_id" type="number" min="1" required></label>
    <label>Instalment <input name="instalment_number" type="number" min="1" required></label>
    <label>Amount (€) <input name="amount" inputmode="decimal" pattern="\\d+(\\.\\d{1,2})?" required></label>
    <label>Paid on <input name="paid_on" type="date" required></label>
    <button type="submit">Save changes</button>
    <button type="button" data-action="cancel">Cancel</button>
  `;
  const editTitle = document.createElement("p");
  editTitle.hidden = true;
  paymentTable.before(editTitle, editForm);

  let editingId = null;

  function openEdit(payment) {
    editingId = payment.id;
    for (const name of ["purchase_id", "instalment_number", "amount", "paid_on"]) {
      editForm.elements[name].value = payment[name];
    }
    editTitle.textContent = `Editing payment ${payment.id}`;
    editTitle.hidden = false;
    editForm.hidden = false;
    editForm.elements.amount.focus();
  }

  function closeEdit() {
    editingId = null;
    editForm.reset();
    editForm.hidden = true;
    editTitle.hidden = true;
  }

  editForm.querySelector('[data-action="cancel"]').onclick = closeEdit;

  editForm.onsubmit = (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(editForm));
    const id = editingId;
    run(async () => {
      await paymentRequest(id, "PUT", {
        ...f,
        purchase_id: Number(f.purchase_id),
        instalment_number: Number(f.instalment_number),
      });
      closeEdit();
    });
  };

  // Adds an Actions column with Edit and Delete to each row of the list.
  // app.js rebuilds the list on every reload, so this file watches the list
  // and adds the column again whenever its rows change.
  let adding = false;
  let again = false;

  async function addPaymentActions() {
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
        addPaymentActions().catch(showError);
      }
    }
  }

  async function addActionsColumn() {
    const list = $("payment-list");
    const payments = await api("schedule");
    const paymentsById = new Map(payments.map((p) => [String(p.id), p]));

    const headerRow = paymentTable.tHead.rows[0];
    if (headerRow.cells.length === 5) {
      const th = document.createElement("th");
      th.textContent = "Actions";
      headerRow.append(th);
    }

    observer.disconnect();
    const rows = [...list.rows];
    if (!payments.length && rows[0]) rows[0].cells[0].colSpan = 6;
    for (const tr of rows) {
      if (tr.cells.length !== 5) continue;
      const payment = paymentsById.get(tr.cells[0].textContent);
      if (payment) tr.append(actionsCell(payment));
    }
    observer.observe(list, { childList: true });
  }

  function actionsCell(payment) {
    const edit = document.createElement("button");
    edit.type = "button";
    edit.textContent = "Edit";
    edit.onclick = () => openEdit(payment);

    const del = document.createElement("button");
    del.type = "button";
    del.textContent = "Delete";
    del.onclick = () => {
      const question = `Delete payment ${payment.id} `
        + `(purchase ${payment.purchase_id}, instalment ${payment.instalment_number})?`;
      if (!confirm(question)) return;
      run(async () => {
        await paymentRequest(payment.id, "DELETE");
        if (editingId === payment.id) closeEdit();
      });
    };

    const td = document.createElement("td");
    td.append(edit, del);
    return td;
  }

  const observer = new MutationObserver(() => addPaymentActions().catch(showError));
  addPaymentActions().catch(showError);
})();