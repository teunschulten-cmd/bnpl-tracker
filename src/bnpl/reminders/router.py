"""HTTP endpoints for reminders: create and list.

Owner: Máximo Beras-Goico.

POST /api/reminders/ checks the unpaid instalments on a day and writes a
reminder for each one that is overdue, due that day, or due within the next
`within_days` days. GET /api/reminders/ lists the reminders already stored.
Amounts in the JSON are decimal strings, for example "33.33", never floats.
"""

from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_serializer
from sqlalchemy.orm import Session

from bnpl.db import get_session
from bnpl.reminders.service import create_reminders, list_reminders

router = APIRouter(prefix="/api/reminders", tags=["reminders"])


SessionDep = Annotated[Session, Depends(get_session)]


class ReminderCheckIn(BaseModel):
    """Body of POST /api/reminders/.

    `today` is the day to check; it defaults to the current date.
    """

    today: date | None = None
    within_days: int = Field(default=7, ge=0, le=365)


class ReminderOut(BaseModel):
    """A stored reminder."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    purchase_id: int
    instalment_number: int
    due_date: date
    amount: Decimal
    status: str
    days: int
    message: str
    reminded_on: date

    @field_serializer("amount")
    def serialize_amount(self, value: Decimal) -> str:
        return f"{value:.2f}"


@router.post("/", status_code=201, response_model=list[ReminderOut])
def create_reminders_for_day(
    body: ReminderCheckIn, session: SessionDep
) -> list[ReminderOut]:
    today = body.today or date.today()
    rows = create_reminders(session, today=today, within_days=body.within_days)
    return [ReminderOut.model_validate(row) for row in rows]


@router.get("/", response_model=list[ReminderOut])
def list_all_reminders(session: SessionDep) -> list[ReminderOut]:
    return [ReminderOut.model_validate(row) for row in list_reminders(session)]
