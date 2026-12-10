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