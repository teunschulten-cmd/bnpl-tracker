"""HTTP endpoints for the schedule: payments of instalments.

Owner: Justin Van Vuren.

POST /api/schedule/ marks an instalment as paid, GET /api/schedule/ lists the
payments, and GET, PUT and DELETE /api/schedule/{payment_id} read, change and
delete one payment. GET /api/schedule/status/{purchase_id} gives the status of
each instalment of a purchase on a day (today by default), with totals.
Amounts in the JSON are decimal strings, never floats.
"""

from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from bnpl.db import get_session
from bnpl.schedule.service import (
    delete_payment,
    get_payment,
    list_payments,
    purchase_status,
    record_payment,
    update_payment,
)

router = APIRouter(prefix="/api/schedule", tags=["schedule"])

SessionDep = Annotated[Session, Depends(get_session)]


class PaymentIn(BaseModel):
    """Body of POST and PUT /api/schedule/."""

    purchase_id: int = Field(ge=1)
    instalment_number: int = Field(ge=1)
    amount: Decimal = Field(gt=0, decimal_places=2)
    paid_on: date


class PaymentOut(PaymentIn):
    """A stored payment, with its id."""

    model_config = ConfigDict(from_attributes=True)

    id: int


class InstalmentStatusOut(BaseModel):
    """One instalment and its status: "paid", "overdue" or "open"."""

    model_config = ConfigDict(from_attributes=True)

    number: int
    due_date: date
    amount: Decimal
    status: str
    paid_on: date | None


class PurchaseStatusOut(BaseModel):
    """The instalments of a purchase on a day, with the totals."""

    model_config = ConfigDict(from_attributes=True)

    purchase_id: int
    on: date
    instalments: list[InstalmentStatusOut]
    paid: Decimal
    overdue: Decimal
    outstanding: Decimal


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


@router.get("/status/{purchase_id}", response_model=PurchaseStatusOut)
def get_purchase_status(
    purchase_id: int, session: SessionDep, on: date | None = None
) -> PurchaseStatusOut:
    try:
        status = purchase_status(session, purchase_id, on or date.today())
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return PurchaseStatusOut.model_validate(status)


@router.get("/{payment_id}", response_model=PaymentOut)
def get_one_payment(payment_id: int, session: SessionDep) -> PaymentOut:
    row = get_payment(session, payment_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"there is no payment {payment_id}")
    return PaymentOut.model_validate(row)


@router.put("/{payment_id}", response_model=PaymentOut)
def update_one_payment(
    payment_id: int, body: PaymentIn, session: SessionDep
) -> PaymentOut:
    try:
        row = update_payment(
            session,
            payment_id,
            purchase_id=body.purchase_id,
            instalment_number=body.instalment_number,
            amount=body.amount,
            paid_on=body.paid_on,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if row is None:
        raise HTTPException(status_code=404, detail=f"there is no payment {payment_id}")
    return PaymentOut.model_validate(row)


@router.delete("/{payment_id}", status_code=204)
def delete_one_payment(payment_id: int, session: SessionDep) -> None:
    if not delete_payment(session, payment_id):
        raise HTTPException(status_code=404, detail=f"there is no payment {payment_id}")
