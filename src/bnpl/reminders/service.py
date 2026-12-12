"""Business rules for reminders. No HTTP here: data in, data out.

Owner: Máximo Beras-Goico.

`find_reminders` is pure: it takes purchases, the instalments already paid
and a day, and returns the reminders for that day. The other functions read
and write the database: create, list, get, update (move a reminder to another
day and work out its status again) and delete.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from bnpl.purchases.service import Purchase, record_purchase
from bnpl.purchases.tables import PurchaseRow
from bnpl.reminders.tables import ReminderRow
from bnpl.schedule.tables import PaymentRow

OVERDUE = "overdue"
DUE_TODAY = "due_today"
DUE_SOON = "due_soon"


@dataclass(frozen=True)
class Reminder:
    """A reminder for one unpaid instalment on one day.

    `days` is how many days late the instalment is (overdue), 0 (due today),
    or how many days are left before it is due (due soon).
    """

    purchase_id: int
    instalment_number: int
    due_date: date
    amount: Decimal
    status: str
    days: int
    message: str


def _days(count: int) -> str:
    return "1 day" if count == 1 else f"{count} days"


def reminder_message(
    purchase: Purchase, instalment_number: int, status: str, days: int
) -> str:
    """The text of a reminder, for example
    "Zalando (Klarna): instalment 2 of 3, 33.33, is due in 3 days (2026-12-04)."
    """
    instalment = purchase.instalments[instalment_number - 1]
    what = (
        f"{purchase.merchant} ({purchase.provider}): instalment "
        f"{instalment_number} of {len(purchase.instalments)}, "
        f"{instalment.amount:.2f},"
    )
    due = instalment.due_date.isoformat()
    if status == OVERDUE:
        return f"{what} is {_days(days)} overdue (it was due on {due})."
    if status == DUE_TODAY:
        return f"{what} is due today ({due})."
    if status == DUE_SOON:
        return f"{what} is due in {_days(days)} ({due})."
    raise ValueError(f"unknown reminder status {status!r}")


def find_reminders(
    purchases: Mapping[int, Purchase],
    paid: Iterable[tuple[int, int]],
    today: date,
    within_days: int,
) -> list[Reminder]:
    """The reminders for `today`.

    `purchases` maps a purchase id to the purchase. `paid` holds
    (purchase id, instalment number) for every instalment already paid; those
    get no reminder. An unpaid instalment gets a reminder if it is overdue, due
    today, or due within `within_days` days after today. The list is sorted by
    due date, oldest first.
    """
    if within_days < 0:
        raise ValueError(f"the number of days can't be negative, not {within_days}")
    paid_set = set(paid)
    reminders = []
    for purchase_id, purchase in purchases.items():
        for instalment in purchase.instalments:
            if (purchase_id, instalment.number) in paid_set:
                continue
            delta = (instalment.due_date - today).days
            if delta < 0:
                status, days = OVERDUE, -delta
            elif delta == 0:
                status, days = DUE_TODAY, 0
            elif delta <= within_days:
                status, days = DUE_SOON, delta
            else:
                continue
            reminders.append(
                Reminder(
                    purchase_id=purchase_id,
                    instalment_number=instalment.number,
                    due_date=instalment.due_date,
                    amount=instalment.amount,
                    status=status,
                    days=days,
                    message=reminder_message(purchase, instalment.number, status, days),
                )
            )
    reminders.sort(key=lambda r: (r.due_date, r.purchase_id, r.instalment_number))
    return reminders


def _purchase_from_row(row: PurchaseRow) -> Purchase:
    return record_purchase(
        merchant=row.merchant,
        provider=row.provider,
        total=row.total,
        purchase_date=row.purchase_date,
        count=row.instalment_count,
        interval_days=row.interval_days,
        first_due=row.first_due,
    )


def create_reminders(
    session: Session, today: date, within_days: int
) -> list[ReminderRow]:
    """Writes the reminders for `today` and returns the new rows.

    Reads the purchases and the payments from the database. An instalment that
    already has a reminder for `today` is not written again.
    """
    purchases = {
        row.id: _purchase_from_row(row) for row in session.scalars(select(PurchaseRow))
    }
    paid = [
        tuple(row)
        for row in session.execute(
            select(PaymentRow.purchase_id, PaymentRow.instalment_number)
        )
    ]
    already = {
        tuple(row)
        for row in session.execute(
            select(ReminderRow.purchase_id, ReminderRow.instalment_number).where(
                ReminderRow.reminded_on == today
            )
        )
    }
    rows = [
        ReminderRow(
            purchase_id=r.purchase_id,
            instalment_number=r.instalment_number,
            due_date=r.due_date,
            amount=r.amount,
            status=r.status,
            days=r.days,
            message=r.message,
            reminded_on=today,
        )
        for r in find_reminders(purchases, paid, today, within_days)
        if (r.purchase_id, r.instalment_number) not in already
    ]
    session.add_all(rows)
    session.commit()
    for row in rows:
        session.refresh(row)
    return rows


def list_reminders(session: Session) -> list[ReminderRow]:
    """All stored reminders, by the day they were made and then by due date."""
    query = select(ReminderRow).order_by(
        ReminderRow.reminded_on, ReminderRow.due_date, ReminderRow.id
    )
    return list(session.scalars(query))


def get_reminder(session: Session, reminder_id: int) -> ReminderRow | None:
    """One stored reminder, or None if there is no reminder with that id."""
    return session.get(ReminderRow, reminder_id)


def update_reminder(
    session: Session, reminder_id: int, reminded_on: date
) -> ReminderRow | None:
    """Moves a reminder to `reminded_on` and works out its status again.

    Returns None if there is no reminder with that id. Raises ValueError if the
    instalment is paid by now, or if it already has a reminder on that day.
    """
    row = session.get(ReminderRow, reminder_id)
    if row is None:
        return None
    clash = session.scalar(
        select(ReminderRow.id).where(
            ReminderRow.purchase_id == row.purchase_id,
            ReminderRow.instalment_number == row.instalment_number,
            ReminderRow.reminded_on == reminded_on,
            ReminderRow.id != reminder_id,
        )
    )
    if clash is not None:
        raise ValueError(
            f"instalment {row.instalment_number} of purchase {row.purchase_id} "
            f"already has a reminder on {reminded_on} (reminder {clash})"
        )
    paid = session.scalar(
        select(PaymentRow.id).where(
            PaymentRow.purchase_id == row.purchase_id,
            PaymentRow.instalment_number == row.instalment_number,
        )
    )
    if paid is not None:
        raise ValueError(
            f"instalment {row.instalment_number} of purchase {row.purchase_id} "
            "is already paid"
        )
    purchase = _purchase_from_row(session.get(PurchaseRow, row.purchase_id))
    # A window that reaches the due date, so a due-soon instalment is found too.
    window = max((row.due_date - reminded_on).days, 0)
    [found] = [
        r
        for r in find_reminders({row.purchase_id: purchase}, [], reminded_on, window)
        if r.instalment_number == row.instalment_number
    ]
    row.reminded_on = reminded_on
    row.status, row.days, row.message = found.status, found.days, found.message
    session.commit()
    session.refresh(row)
    return row


def delete_reminder(session: Session, reminder_id: int) -> bool:
    """Deletes a reminder. Returns False if there is no reminder with that id."""
    row = session.get(ReminderRow, reminder_id)
    if row is None:
        return False
    session.delete(row)
    session.commit()
    return True
