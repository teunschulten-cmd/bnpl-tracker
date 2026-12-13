"""Late fee rules. Owner: Adrián Bernal."""

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bnpl.fees.tables import LateFeeRow
from bnpl.providers.tables import ProviderRow
from bnpl.purchases.tables import PurchaseRow
from bnpl.schedule.tables import PaymentRow


def fee_for(session: Session, provider_name: str) -> Decimal:
    """What this provider charges for a late instalment."""
    # lower() so "Klarna" and "klarna" count as the same provider
    same_name = func.lower(ProviderRow.name) == provider_name.lower()
    provider = session.scalars(select(ProviderRow).where(same_name)).first()
    if provider is None:
        # better an error than a made-up amount in someone's debt
        raise ValueError(f"add the provider {provider_name} first")
    return provider.fixed_fee


def charge_late_fee(
    session: Session, purchase_id: int, instalment_number: int, checked_on: date
) -> LateFeeRow:
    purchase = session.get(PurchaseRow, purchase_id)
    if purchase is None:
        raise ValueError(f"there is no purchase {purchase_id}")
    if not 1 <= instalment_number <= purchase.instalment_count:
        raise ValueError(f"there is no instalment {instalment_number}")

    due = purchase.first_due + timedelta(
        days=purchase.interval_days * (instalment_number - 1)
    )
    payment = session.scalars(
        select(PaymentRow).filter_by(
            purchase_id=purchase_id, instalment_number=instalment_number
        )
    ).first()
    # if it was paid, count the days until it was paid; if not, until checked_on
    last_day = payment.paid_on if payment else checked_on
    days_late = (last_day - due).days
    if days_late <= 0:
        raise ValueError("this instalment is not late")

    fee = LateFeeRow(
        purchase_id=purchase_id,
        instalment_number=instalment_number,
        days_late=days_late,
        amount=fee_for(session, purchase.provider),
        checked_on=checked_on,
    )
    session.add(fee)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise ValueError("this instalment already has a late fee") from None
    return fee


def list_late_fees(session: Session) -> list[LateFeeRow]:
    return list(session.scalars(select(LateFeeRow).order_by(LateFeeRow.id)))


def get_late_fee(session: Session, fee_id: int) -> LateFeeRow | None:
    return session.get(LateFeeRow, fee_id)


def change_amount(session: Session, fee_id: int, amount: Decimal) -> LateFeeRow | None:
    """Change what a fee costs, for example to reduce it or waive it (0)."""
    fee = session.get(LateFeeRow, fee_id)
    if fee is None:
        return None
    fee.amount = amount
    session.commit()
    return fee


def delete_late_fee(session: Session, fee_id: int) -> bool:
    fee = session.get(LateFeeRow, fee_id)
    if fee is None:
        return False
    session.delete(fee)
    session.commit()
    return True