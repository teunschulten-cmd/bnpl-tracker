"""The late_fees table. Owner: Adrián Bernal."""

from datetime import date
from decimal import Decimal

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from bnpl.db import Base, Money


class LateFeeRow(Base):
    __tablename__ = "late_fees"
    # one fee per instalment, so it can't be charged twice
    __table_args__ = (UniqueConstraint("purchase_id", "instalment_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id"))
    instalment_number: Mapped[int]
    days_late: Mapped[int]
    amount: Mapped[Decimal] = mapped_column(Money)
    checked_on: Mapped[date]