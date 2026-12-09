"""Create, read, update and delete late fees under /api/fees/. Owner: Adrián Bernal."""

from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from bnpl.db import get_session
from bnpl.fees.service import (
    change_amount,
    charge_late_fee,
    delete_late_fee,
    get_late_fee,
    list_late_fees,
)

router = APIRouter(prefix="/api/fees", tags=["fees"])
SessionDep = Annotated[Session, Depends(get_session)]


class FeeIn(BaseModel):
    purchase_id: int
    instalment_number: int
    checked_on: date


class FeeOut(FeeIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    days_late: int
    amount: Decimal


class FeeChange(BaseModel):
    amount: Decimal = Field(ge=0, decimal_places=2)


@router.post("/", status_code=201)
def create_fee(body: FeeIn, session: SessionDep) -> FeeOut:
    try:
        fee = charge_late_fee(
            session, body.purchase_id, body.instalment_number, body.checked_on
        )
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    return FeeOut.model_validate(fee)


@router.get("/")
def list_fees(session: SessionDep) -> list[FeeOut]:
    return [FeeOut.model_validate(fee) for fee in list_late_fees(session)]


@router.get("/{fee_id}")
def get_fee(fee_id: int, session: SessionDep) -> FeeOut:
    fee = get_late_fee(session, fee_id)
    if fee is None:
        raise HTTPException(404, f"there is no late fee {fee_id}")
    return FeeOut.model_validate(fee)


@router.put("/{fee_id}")
def update_fee(fee_id: int, body: FeeChange, session: SessionDep) -> FeeOut:
    fee = change_amount(session, fee_id, body.amount)
    if fee is None:
        raise HTTPException(404, f"there is no late fee {fee_id}")
    return FeeOut.model_validate(fee)


@router.delete("/{fee_id}", status_code=204)
def delete_fee(fee_id: int, session: SessionDep) -> None:
    if not delete_late_fee(session, fee_id):
        raise HTTPException(404, f"there is no late fee {fee_id}")