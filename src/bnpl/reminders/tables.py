"""The reminders table.

Owner: Máximo Beras-Goico.

One row per reminder: an unpaid instalment of a purchase that was overdue,
due that day, or due soon on the day the reminder was made. The same
instalment gets at most one reminder per day (`reminded_on`), so checking
twice on the same day does not duplicate them.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from bnpl.db import Base, Money


class ReminderRow(Base):
    """One row of the table `reminders`."""

    __tablename__ = "reminders"
    __table_args__ = (
        UniqueConstraint("purchase_id", "instalment_number", "reminded_on"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id"))
    instalment_number: Mapped[int] = mapped_column(Integer)
    due_date: Mapped[date]
    amount: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(20))
    days: Mapped[int] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(String(500))
    reminded_on: Mapped[date]
