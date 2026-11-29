"""HTTP endpoints for the schedule: record and list payments.

Owner: Justin Van Vuren.

POST /api/schedule/ marks an instalment of a purchase as paid and writes the
payment to the database. GET /api/schedule/ lists the payments already stored.
Amounts in the JSON are decimal strings, for example "25.00", never floats.
"""

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from bnpl.db import get_session
from bnpl.schedule.service import list_payments, record_payment

router = APIRouter(prefix="/api/schedule", tags=["schedule"])


def _session() -> Iterator[Session]:
    """One session per request, closed when the response is sent."""
    with get_session() as session:
        yield session


SessionDep = Annotated[Session, Depends(_session)]


class PaymentIn(BaseModel):
    """Body of POST /api/schedule/."""

    purchase_id: int = Field(ge=1)
    instalment_number: int = Field(ge=1)
    amount: Decimal = Field(gt=0, decimal_places=2)
    paid_on: date


class PaymentOut(PaymentIn):
    """A stored payment, with its id."""

    model_config = ConfigDict(from_attributes=True)

    id: int


@router.post("/", status_code=201, response_model=PaymentOut)
def create_payment(body: PaymentIn, session: SessionDep) -> PaymentOut:
    try:
        row = record_payment(
            session,
            purchase_id=body.purchase_id,
            instalment_number=body.instalment_number,
            amount=body.amount,
            paid_on=body.paid_on,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return PaymentOut.model_validate(row)


@router.get("/", response_model=list[PaymentOut])
def list_all_payments(session: SessionDep) -> list[PaymentOut]:
    return [PaymentOut.model_validate(row) for row in list_payments(session)]
