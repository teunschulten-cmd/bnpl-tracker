"""HTTP endpoints for the overview: create and list snapshots.

Owner: Apollo Brown.

POST /api/overview/ reads the purchases and payments already in the database,
works out the debt still owed (bnpl.overview.service), and stores it as a row
of overview_snapshots. GET /api/overview/ lists the stored snapshots. Amounts
in the JSON are decimal strings, for example "100.00", never floats.
"""

import json
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_serializer
from sqlalchemy import select
from sqlalchemy.orm import Session

from bnpl.db import get_session
from bnpl.overview.service import OpenInstalment, build_snapshot, unpaid_instalments
from bnpl.overview.tables import OverviewSnapshotRow
from bnpl.purchases.service import record_purchase
from bnpl.purchases.tables import PurchaseRow
from bnpl.schedule.tables import PaymentRow

router = APIRouter(prefix="/api/overview", tags=["overview"])
SessionDep = Annotated[Session, Depends(get_session)]


class SnapshotIn(BaseModel):
    """Body of POST /api/overview/. Leave taken_on out to use today."""

    taken_on: date | None = None


class SnapshotOut(BaseModel):
    """A stored snapshot, as the API returns it."""

    id: int
    taken_on: date
    total_outstanding: Decimal
    by_provider: dict[str, Decimal]
    by_month: dict[str, Decimal]

    @field_serializer("total_outstanding")
    def serialize_total(self, value: Decimal) -> str:
        return str(value)

    @field_serializer("by_provider", "by_month")
    def serialize_breakdown(self, value: dict[str, Decimal]) -> dict[str, str]:
        return {key: str(amount) for key, amount in value.items()}


def _open_instalments(session: Session) -> list[OpenInstalment]:
    """Every unpaid instalment, from the purchases and payments tables."""
    paid: dict[int, set[int]] = {}
    for payment in session.scalars(select(PaymentRow)):
        paid.setdefault(payment.purchase_id, set()).add(payment.instalment_number)
    instalments: list[OpenInstalment] = []
    for row in session.scalars(select(PurchaseRow)):
        purchase = record_purchase(
            merchant=row.merchant,
            provider=row.provider,
            total=row.total,
            purchase_date=row.purchase_date,
            count=row.instalment_count,
            interval_days=row.interval_days,
            first_due=row.first_due,
        )
        instalments += unpaid_instalments(purchase, paid.get(row.id, set()))
    return instalments


def _to_out(row: OverviewSnapshotRow) -> SnapshotOut:
    return SnapshotOut(
        id=row.id,
        taken_on=row.taken_on,
        total_outstanding=row.total_outstanding,
        by_provider={k: Decimal(v) for k, v in json.loads(row.by_provider).items()},
        by_month={k: Decimal(v) for k, v in json.loads(row.by_month).items()},
    )


@router.post("/", status_code=201, response_model=SnapshotOut)
def create_snapshot(body: SnapshotIn, session: SessionDep) -> SnapshotOut:
    taken_on = body.taken_on or date.today()
    try:
        snapshot = build_snapshot(_open_instalments(session), taken_on)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    row = OverviewSnapshotRow(
        taken_on=snapshot.taken_on,
        total_outstanding=snapshot.total_outstanding,
        by_provider=json.dumps({k: str(v) for k, v in snapshot.by_provider.items()}),
        by_month=json.dumps({k: str(v) for k, v in snapshot.by_month.items()}),
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return _to_out(row)


@router.get("/", response_model=list[SnapshotOut])
def list_snapshots(session: SessionDep) -> list[SnapshotOut]:
    rows = session.scalars(select(OverviewSnapshotRow).order_by(OverviewSnapshotRow.id))
    return [_to_out(row) for row in rows]
