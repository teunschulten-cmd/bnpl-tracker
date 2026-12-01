"""POST and GET /api/fees/. Owner: Adrián Bernal."""

from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from bnpl.db import get_session
from bnpl.fees.service import charge_late_fee, list_late_fees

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