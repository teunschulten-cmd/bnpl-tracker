"""Business rules for payments. No HTTP here: data in, data out.

Owner: Justin Van Vuren.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from bnpl.purchases.tables import PurchaseRow
from bnpl.schedule.tables import PaymentRow


def record_payment(
    session: Session,
    purchase_id: int,
    instalment_number: int,
    amount: Decimal,
    paid_on: date,
) -> PaymentRow:
    """Marks one instalment of a purchase as paid. Raises ValueError if refused."""
    purchase = session.get(PurchaseRow, purchase_id)
    if purchase is None:
        raise ValueError(f"there is no purchase {purchase_id}")
    if not 1 <= instalment_number <= purchase.instalment_count:
        raise ValueError(
            f"purchase {purchase_id} has instalments 1 to {purchase.instalment_count}"
        )
    already_paid = session.scalars(
        select(PaymentRow).where(
            PaymentRow.purchase_id == purchase_id,
            PaymentRow.instalment_number == instalment_number,
        )
    ).first()
    if already_paid is not None:
        raise ValueError(
            f"instalment {instalment_number} of purchase {purchase_id} is already paid"
        )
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
