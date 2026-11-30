
"""Database table for BNPL providers.

Owner: Carolina Romo.
"""

from decimal import Decimal

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from bnpl.db import Base, Money


class ProviderRow(Base):
    __tablename__ = "providers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    installments: Mapped[int] = mapped_column(Integer)
    interval_days: Mapped[int] = mapped_column(Integer)

    late_fee_rule: Mapped[str] = mapped_column(String(200))
    fixed_fee: Mapped[Decimal] = mapped_column(Money)
