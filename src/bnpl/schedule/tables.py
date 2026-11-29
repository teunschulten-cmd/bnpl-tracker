"""The payments table.

Owner: Justin Van Vuren.

The purchases module stores each purchase and computes its instalments.
This module records which instalments have been paid: one row per payment.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import ForeignKey, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from bnpl.db import Base, Money


class PaymentRow(Base):
    """One row of the table `payments`: one paid instalment."""

    __tablename__ = "payments"
    __table_args__ = (UniqueConstraint("purchase_id", "instalment_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id"))
    instalment_number: Mapped[int] = mapped_column(Integer)
    amount: Mapped[Decimal] = mapped_column(Money)
    paid_on: Mapped[date]
