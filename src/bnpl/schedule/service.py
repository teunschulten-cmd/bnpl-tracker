"""Business rules for payments. No HTTP here: data in, data out.

Owner: Justin Van Vuren.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from bnpl.purchases.service import record_purchase
from bnpl.purchases.tables import PurchaseRow
from bnpl.schedule.tables import PaymentRow


def _check_payment(
    session: Session,
    purchase_id: int,
    instalment_number: int,
    payment_id: int | None = None,
) -> None:
    """Raises ValueError if this payment breaks a rule. When updating, payment_id
    is the payment being changed, so it doesn't count as paying twice."""
    purchase = session.get(PurchaseRow, purchase_id)
    if purchase is None:
        raise ValueError(f"there is no purchase {purchase_id}")
    if not 1 <= instalment_number <= purchase.instalment_count:
        raise ValueError(
            f"purchase {purchase_id} has instalments 1 to {purchase.instalment_count}"
        )
    query = select(PaymentRow).where(
        PaymentRow.purchase_id == purchase_id,
        PaymentRow.instalment_number == instalment_number,
    )
    if payment_id is not None:
        query = query.where(PaymentRow.id != payment_id)
    if session.scalars(query).first() is not None:
        raise ValueError(
            f"instalment {instalment_number} of purchase {purchase_id} is already paid"
        )


def record_payment(
    session: Session,
    purchase_id: int,
    instalment_number: int,
    amount: Decimal,
    paid_on: date,
) -> PaymentRow:
    """Marks one instalment of a purchase as paid. Raises ValueError if refused."""
    _check_payment(session, purchase_id, instalment_number)
    row = PaymentRow(
        purchase_id=purchase_id,
        instalment_number=instalment_number,
        amount=amount,
        paid_on=paid_on,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def list_payments(session: Session) -> list[PaymentRow]:
    """All recorded payments, oldest first."""
    query = select(PaymentRow).order_by(PaymentRow.paid_on, PaymentRow.id)
    return list(session.scalars(query))


def get_payment(session: Session, payment_id: int) -> PaymentRow | None:
    """The payment with this id, or None if there is none."""
    return session.get(PaymentRow, payment_id)


def update_payment(
    session: Session,
    payment_id: int,
    purchase_id: int,
    instalment_number: int,
    amount: Decimal,
    paid_on: date,
) -> PaymentRow | None:
    """Changes a payment. Returns None if there is no payment with this id,
    and raises ValueError if the new values break a rule."""
    row = session.get(PaymentRow, payment_id)
    if row is None:
        return None
    _check_payment(session, purchase_id, instalment_number, payment_id=payment_id)
    row.purchase_id = purchase_id
    row.instalment_number = instalment_number
    row.amount = amount
    row.paid_on = paid_on
    session.commit()
    session.refresh(row)
    return row


def delete_payment(session: Session, payment_id: int) -> bool:
    """Deletes a payment. Returns False if there is no payment with this id."""
    row = session.get(PaymentRow, payment_id)
    if row is None:
        return False
    session.delete(row)
    session.commit()
    return True


@dataclass(frozen=True)
class InstalmentStatus:
    """One instalment of a purchase and its status on a given day:
    "paid", "overdue" or "open"."""

    number: int
    due_date: date
    amount: Decimal
    status: str
    paid_on: date | None


@dataclass(frozen=True)
class PurchaseStatus:
    """Every instalment of a purchase with its status on day `on`, and totals."""

    purchase_id: int
    on: date
    instalments: tuple[InstalmentStatus, ...]
    paid: Decimal
    overdue: Decimal
    outstanding: Decimal


def purchase_status(session: Session, purchase_id: int, on: date) -> PurchaseStatus:
    """The status of each instalment of a purchase on day `on`.

    An instalment is paid if there is a payment for it, overdue if not and its
    due date is before `on` (the due day itself is still open), else open.
    Raises ValueError if there is no purchase with this id.
    """
    row = session.get(PurchaseRow, purchase_id)
    if row is None:
        raise ValueError(f"there is no purchase {purchase_id}")
    purchase = record_purchase(
        merchant=row.merchant,
        provider=row.provider,
        total=row.total,
        purchase_date=row.purchase_date,
        count=row.instalment_count,
        interval_days=row.interval_days,
        first_due=row.first_due,
    )
    query = select(PaymentRow).where(PaymentRow.purchase_id == purchase_id)
    payments = {p.instalment_number: p for p in session.scalars(query)}

    instalments = []
    for instalment in purchase.instalments:
        payment = payments.get(instalment.number)
        if payment is not None:
            status = "paid"
        elif instalment.due_date < on:
            status = "overdue"
        else:
            status = "open"
        instalments.append(
            InstalmentStatus(
                number=instalment.number,
                due_date=instalment.due_date,
                amount=instalment.amount,
                status=status,
                paid_on=None if payment is None else payment.paid_on,
            )
        )

    def total_of(status: str) -> Decimal:
        amounts = (i.amount for i in instalments if i.status == status)
        return sum(amounts, Decimal("0.00"))

    paid = total_of("paid")
    return PurchaseStatus(
        purchase_id=purchase_id,
        on=on,
        instalments=tuple(instalments),
        paid=paid,
        overdue=total_of("overdue"),
        outstanding=purchase.total - paid,
    )
