"""The overview_snapshots table.

Owner: Apollo Brown.

An overview snapshot is the module's main entity: the debt still owed at one
moment, worked out from the purchases and payments already in the database.
POST /api/overview/ calculates a snapshot and stores it; GET /api/overview/
lists the stored snapshots.

The total is Money (whole cents in the database, Decimal in Python). The
breakdowns per provider and per month are stored as JSON text whose amounts
are decimal strings, for example {"Klarna": "120.00"}, never floats.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import Text
from sqlalchemy.orm import Mapped, mapped_column

from bnpl.db import Base, Money


class OverviewSnapshotRow(Base):
    """One row of the table `overview_snapshots`."""

    __tablename__ = "overview_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    taken_on: Mapped[date]
    total_outstanding: Mapped[Decimal] = mapped_column(Money)
    by_provider: Mapped[str] = mapped_column(Text)
    by_month: Mapped[str] = mapped_column(Text)
