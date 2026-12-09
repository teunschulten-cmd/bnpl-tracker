"""Record purchases and split them into instalments.

Owner: Teun Schulten.

A BNPL purchase is paid in a fixed number of instalments, the first one on a
given date and the next ones a fixed number of days apart. This module turns a
purchase into its instalments: the amount of each one, in whole cents, and its
due date. The number of instalments and the days between them come from the
provider's rules (`providers`). This package also stores purchases in the
shared database and exposes them at /api/purchases/.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import delete
from sqlalchemy.orm import Session

from bnpl.purchases.tables import PurchaseRow

CENT = Decimal("0.01")


@dataclass(frozen=True)
class Instalment:
    """One payment of a purchase. `number` starts at 1."""

    number: int
    due_date: date
    amount: Decimal


@dataclass(frozen=True)
class Purchase:
    """A purchase paid with a BNPL provider, and its instalments."""

    merchant: str
    provider: str
    total: Decimal
    purchase_date: date
    instalments: tuple[Instalment, ...]


def split_amount(total: Decimal, count: int) -> list[Decimal]:
    """Splits `total` into `count` amounts in whole cents that add up to `total`.

    The amounts are as equal as possible. The cents that don't divide evenly go
    to the first instalments, one cent each: 100.00 in 3 is 33.34, 33.33, 33.33.
    """
    if count < 1:
        raise ValueError(f"there must be at least 1 instalment, not {count}")
    if total <= 0:
        raise ValueError(f"the total must be positive, not {total}")
    if total != total.quantize(CENT):
        raise ValueError(f"{total} has fractions of a cent")
    cents = int(total * 100)
    base, rest = divmod(cents, count)
    return [Decimal(base + (1 if i < rest else 0)).scaleb(-2) for i in range(count)]


def due_dates(first_due: date, count: int, interval_days: int) -> list[date]:
    """The due dates of `count` instalments, `interval_days` apart."""
    if count < 1:
        raise ValueError(f"there must be at least 1 instalment, not {count}")
    if interval_days < 1:
        raise ValueError(
            f"the days between instalments must be at least 1, not {interval_days}"
        )
    return [first_due + timedelta(days=interval_days * i) for i in range(count)]


def record_purchase(
    merchant: str,
    provider: str,
    total: Decimal,
    purchase_date: date,
    count: int,
    interval_days: int,
    first_due: date | None = None,
) -> Purchase:
    """A purchase with its instalments.

    The first instalment is due on `first_due`, or on the day of the purchase if
    it is not given (Klarna and Afterpay charge the first one at checkout).
    """
    if not merchant.strip():
        raise ValueError("the merchant can't be empty")
    if not provider.strip():
        raise ValueError("the provider can't be empty")
    first = purchase_date if first_due is None else first_due
    if first < purchase_date:
        raise ValueError(
            f"the first instalment ({first}) is before the purchase ({purchase_date})"
        )
    amounts = split_amount(total, count)
    dates = due_dates(first, count, interval_days)
    instalments = tuple(
        Instalment(number=i, due_date=d, amount=a)
        for i, (d, a) in enumerate(zip(dates, amounts, strict=True), start=1)
    )
    return Purchase(
        merchant=merchant.strip(),
        provider=provider.strip(),
        total=total,
        purchase_date=purchase_date,
        instalments=instalments,
    )


def get_stored_purchase(session: Session, purchase_id: int) -> PurchaseRow | None:
    return session.get(PurchaseRow, purchase_id)


def update_stored_purchase(
    session: Session, purchase_id: int, purchase: Purchase, interval_days: int
) -> PurchaseRow | None:
    """Replace the stored details of a purchase with a checked `purchase`."""
    row = session.get(PurchaseRow, purchase_id)
    if row is None:
        return None
    row.merchant = purchase.merchant
    row.provider = purchase.provider
    row.total = purchase.total
    row.purchase_date = purchase.purchase_date
    row.instalment_count = len(purchase.instalments)
    row.interval_days = interval_days
    row.first_due = purchase.instalments[0].due_date
    session.commit()
    session.refresh(row)
    return row


def delete_stored_purchase(session: Session, purchase_id: int) -> bool:
    """Delete a purchase and the payments, late fees and reminders about it."""
    row = session.get(PurchaseRow, purchase_id)
    if row is None:
        return False
    # Imported here: the reminders package imports this module when it loads.
    from bnpl.fees.tables import LateFeeRow
    from bnpl.reminders.tables import ReminderRow
    from bnpl.schedule.tables import PaymentRow

    for related in (PaymentRow, LateFeeRow, ReminderRow):
        session.execute(delete(related).where(related.purchase_id == purchase_id))
    session.delete(row)
    session.commit()
    return True
