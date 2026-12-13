// Late fees form. Owner: Adrián Bernal.
// Uses api(), run() and today() from app.js.

const feeForm = $("fee-form");
feeForm.checked_on.value = today();

feeForm.onsubmit = (e) => {
  e.preventDefault();
  const f = Object.fromEntries(new FormData(feeForm));
  run(async () => {
    await api("fees", {
      purchase_id: Number(f.purchase_id),
      instalment_number: Number(f.instalment_number),
      checked_on: f.checked_on,
    });
    feeForm.reset();
    feeForm.checked_on.value = today();
  });
};

// Change and Delete buttons for each late fee.
// app.js redraws the table on every reload, so we watch it and add the buttons again.
// Inside a function so the names don't clash with purchases.js.
(() => {
  // api() in app.js only does GET and POST, so PUT and DELETE go here.
  async function feeRequest(id, method, body) {
    const res = await fetch(`${API}/api/fees/${id}`, body === undefined ? { method } : {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (res.status === 204) return;
    const data = await res.json().catch(() => null);
    if (!res.ok) throw new Error(typeof data?.detail === "string" ? data.detail : "check the amount");
  }

  function buttons(fee) {
    const amount = document.createElement("input");
    amount.value = fee.amount;
    amount.inputMode = "decimal";
    amount.size = 6;

    const change = document.createElement("button");
    change.type = "button";
    change.textContent = "Change";
    change.onclick = () => run(() => feeRequest(fee.id, "PUT", { amount: amount.value }));

    const del = document.createElement("button");
    del.type = "button";
    del.textContent = "Delete";
    del.onclick = () => {
      if (confirm(`Delete the late fee of purchase ${fee.purchase_id}, instalment ${fee.instalment_number}?`)) {
        run(() => feeRequest(fee.id, "DELETE"));
      }
    };

    const td = document.createElement("td");
    td.append(amount, change, del);
    return td;
  }

  // The rows come in the same order as GET /api/fees/, so row i is fee i.
  const list = $("fee-list");
  async function addButtons() {
    const fees = await api("fees");
    watcher.disconnect();
    [...list.rows].forEach((tr, i) => {
      if (fees[i] && tr.cells.length === 4) tr.append(buttons(fees[i]));
    });
    watcher.observe(list, { childList: true });
  }

  const watcher = new MutationObserver(() => addButtons().catch(showError));
  addButtons().catch(showError);
})();