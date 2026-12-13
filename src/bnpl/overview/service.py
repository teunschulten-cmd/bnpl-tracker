"""Total debt per provider and per month.

Owner: Apollo Brown.

The calculations at the top are pure: they take unpaid instalments and add
them up per provider and per month. The functions at the bottom read and write
the database: read the purchases and payments of the other modules, then
create, list, get, update (work the snapshot out again) and delete snapshots.
Every amount is a Decimal in whole cents, never a float, so it can be stored
with the shared Money type (bnpl.db.Money).
"""

import json  # the breakdowns are stored as JSON text
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select  # builds the SELECT queries below
from sqlalchemy.orm import Session  # the database session each function gets

from bnpl.overview.tables import OverviewSnapshotRow  # our table
from bnpl.purchases.service import Purchase, record_purchase  # Teun's module
from bnpl.purchases.tables import PurchaseRow  # Teun's purchases table
from bnpl.schedule.tables import PaymentRow  # Justin's payments table

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


@dataclass(frozen=True)
class OpenInstalment:
    """One instalment that has not been paid yet."""

    provider: str
    due_date: date
    amount: Decimal


@dataclass(frozen=True)
class Snapshot:
    """The debt still owed on one day, in total, per provider and per month."""

    taken_on: date
    total_outstanding: Decimal
    by_provider: dict[str, Decimal]
    by_month: dict[str, Decimal]


def unpaid_instalments(
    purchase: Purchase, paid_numbers: Iterable[int]
) -> list[OpenInstalment]:
    """The instalments of `purchase` whose number is not in `paid_numbers`."""
    paid = set(paid_numbers)
    return [
        OpenInstalment(purchase.provider, i.due_date, i.amount)
        for i in purchase.instalments
        if i.number not in paid
    ]


def _check_amount(amount: Decimal) -> None:
    if not isinstance(amount, Decimal):
        raise TypeError(f"amounts must be Decimal, not {type(amount).__name__}")
    if amount < 0:
        raise ValueError(f"an amount can't be negative: {amount}")
    if amount != amount.quantize(CENT):
        raise ValueError(f"{amount} has fractions of a cent")


def debt_by_provider(instalments: Iterable[OpenInstalment]) -> dict[str, Decimal]:
    """The unpaid amount per provider, sorted by provider name."""
    totals: dict[str, Decimal] = {}
    for i in instalments:
        _check_amount(i.amount)
        totals[i.provider] = totals.get(i.provider, ZERO) + i.amount
    return dict(sorted(totals.items()))


def debt_by_month(instalments: Iterable[OpenInstalment]) -> dict[str, Decimal]:
    """The unpaid amount per due month ("YYYY-MM"), in date order."""
    totals: dict[str, Decimal] = {}
    for i in instalments:
        _check_amount(i.amount)
        month = i.due_date.strftime("%Y-%m")
        totals[month] = totals.get(month, ZERO) + i.amount
    return dict(sorted(totals.items()))


def total_outstanding(
    by_provider: Mapping[str, Decimal], by_month: Mapping[str, Decimal]
) -> Decimal:
    """The total debt, checked against both breakdowns.

    The same unpaid instalments are added up per provider and per month, so
    both breakdowns must give the same total. If they don't, the data is
    inconsistent and a ValueError is raised instead of storing a wrong total.
    """
    for amount in (*by_provider.values(), *by_month.values()):
        _check_amount(amount)
    for month in by_month:
        date.fromisoformat(f"{month}-01")  # raises ValueError if not YYYY-MM
    provider_total = sum(by_provider.values(), ZERO)
    month_total = sum(by_month.values(), ZERO)
    if provider_total != month_total:
        raise ValueError(
            f"per provider adds up to {provider_total} but per month adds up "
            f"to {month_total}"
        )
    return provider_total


def build_snapshot(
    instalments: Iterable[OpenInstalment], taken_on: date
) -> Snapshot:
    """A snapshot of the debt in `instalments` on `taken_on`."""
    items = list(instalments)
    by_provider = debt_by_provider(items)
    by_month = debt_by_month(items)
    return Snapshot(
        taken_on=taken_on,
        total_outstanding=total_outstanding(by_provider, by_month),
        by_provider=by_provider,
        by_month=by_month,
    )


# Database: these functions read the other modules' tables and store snapshots.


def open_instalments(session: Session) -> list[OpenInstalment]:  # the cross-module read
    """Every unpaid instalment, from the purchases and payments tables."""
    paid: dict[int, set[int]] = {}  # purchase id -> instalment numbers already paid
    for payment in session.scalars(select(PaymentRow)):  # every payment in the db
        paid.setdefault(payment.purchase_id, set()).add(  # add it to its purchase
            payment.instalment_number  # the instalment that payment covered
        )  # end of the add call
    instalments: list[OpenInstalment] = []  # what is still owed, filled below
    for row in session.scalars(select(PurchaseRow)):  # every purchase in the db
        purchase = record_purchase(  # rebuild its instalments with Teun's rules
            merchant=row.merchant,  # the shop
            provider=row.provider,  # Klarna, Afterpay, ...
            total=row.total,  # the full price
            purchase_date=row.purchase_date,  # the day it was bought
            count=row.instalment_count,  # how many instalments
            interval_days=row.interval_days,  # days between instalments
            first_due=row.first_due,  # when the first one is due
        )  # end of the rebuild
        # keep only the instalments of this purchase that nobody has paid yet
        instalments += unpaid_instalments(purchase, paid.get(row.id, set()))
    return instalments  # every unpaid instalment of every purchase


# used by both create and update, so the numbers are stored the same way
def _fill_row(row: OverviewSnapshotRow, snapshot: Snapshot) -> None:
    """Copies a calculated snapshot onto a table row."""
    row.taken_on = snapshot.taken_on  # the day of the snapshot
    row.total_outstanding = snapshot.total_outstanding  # the total still owed
    row.by_provider = json.dumps(  # per provider, as JSON text
        {k: str(v) for k, v in snapshot.by_provider.items()}  # amounts as strings
    )  # end of the per provider JSON
    row.by_month = json.dumps(  # per month, as JSON text
        {k: str(v) for k, v in snapshot.by_month.items()}  # amounts as strings
    )  # end of the per month JSON


def create_snapshot(session: Session, taken_on: date) -> OverviewSnapshotRow:  # POST
    """Works out the debt from the database now and stores it as a snapshot.

    Raises ValueError if the two breakdowns don't add up to the same total.
    """
    snapshot = build_snapshot(open_instalments(session), taken_on)  # do the maths
    row = OverviewSnapshotRow()  # a new empty row
    _fill_row(row, snapshot)  # put the numbers on it
    session.add(row)  # stage the insert
    session.commit()  # write it to the database
    session.refresh(row)  # read it back so it has its id
    return row  # the stored snapshot


def list_snapshots(session: Session) -> list[OverviewSnapshotRow]:  # GET the list
    """Every stored snapshot, oldest first."""
    query = select(OverviewSnapshotRow).order_by(OverviewSnapshotRow.id)  # by id
    return list(session.scalars(query))  # run it and return the rows


# GET one
def get_snapshot(session: Session, snapshot_id: int) -> OverviewSnapshotRow | None:
    """One stored snapshot, or None if there is no snapshot with that id."""
    return session.get(OverviewSnapshotRow, snapshot_id)  # look it up by id


def update_snapshot(  # PUT: recalculate one snapshot
    session: Session,  # the database session
    snapshot_id: int,  # which snapshot
    taken_on: date,  # its new day
) -> OverviewSnapshotRow | None:  # the updated row, or None if missing
    """Works a snapshot out again from the current purchases and payments.

    Returns None if there is no snapshot with that id. Raises ValueError if the
    two breakdowns don't add up to the same total.
    """
    row = session.get(OverviewSnapshotRow, snapshot_id)  # find the snapshot
    if row is None:  # no snapshot with that id
        return None  # the router turns this into a 404
    snapshot = build_snapshot(open_instalments(session), taken_on)  # redo the maths
    _fill_row(row, snapshot)  # overwrite the old numbers
    session.commit()  # save the change
    session.refresh(row)  # read it back
    return row  # the updated snapshot


def delete_snapshot(session: Session, snapshot_id: int) -> bool:  # DELETE
    """Deletes a snapshot. Returns False if there is no snapshot with that id."""
    row = session.get(OverviewSnapshotRow, snapshot_id)  # find the snapshot
    if row is None:  # no snapshot with that id
        return False  # the router turns this into a 404
    session.delete(row)  # stage the delete
    session.commit()  # remove it from the database
    return True  # it was deleted
