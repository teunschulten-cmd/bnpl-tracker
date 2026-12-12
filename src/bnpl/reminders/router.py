"""HTTP endpoints for reminders: create and list.

Owner: Máximo Beras-Goico.

POST /api/reminders/ checks the unpaid instalments on a day and writes a
reminder for each one that is overdue, due that day, or due within the next
`within_days` days. GET /api/reminders/ lists the reminders already stored.
GET, PUT and DELETE /api/reminders/{reminder_id} read, move to another day
and delete one reminder.
Amounts in the JSON are decimal strings, for example "33.33", never floats.
"""

from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_serializer
from sqlalchemy.orm import Session

from bnpl.db import get_session
from bnpl.reminders.service import (
    create_reminders,
    delete_reminder,
    get_reminder,
    list_reminders,
    update_reminder,
)

router = APIRouter(prefix="/api/reminders", tags=["reminders"])


SessionDep = Annotated[Session, Depends(get_session)]


class ReminderCheckIn(BaseModel):
    """Body of POST /api/reminders/.

    `today` is the day to check; it defaults to the current date.
    """

    today: date | None = None
    within_days: int = Field(default=7, ge=0, le=365)


class ReminderUpdateIn(BaseModel):
    """Body of PUT /api/reminders/{reminder_id}: the day to move it to.

    The status, days and message are worked out again for that day.
    """

    reminded_on: date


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


def _not_found(reminder_id: int) -> HTTPException:
    return HTTPException(status_code=404, detail=f"there is no reminder {reminder_id}")


@router.get("/{reminder_id}", response_model=ReminderOut)
def get_one_reminder(reminder_id: int, session: SessionDep) -> ReminderOut:
    row = get_reminder(session, reminder_id)
    if row is None:
        raise _not_found(reminder_id)
    return ReminderOut.model_validate(row)


@router.put("/{reminder_id}", response_model=ReminderOut)
def update_one_reminder(
    reminder_id: int, body: ReminderUpdateIn, session: SessionDep
) -> ReminderOut:
    try:
        row = update_reminder(session, reminder_id, body.reminded_on)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if row is None:
        raise _not_found(reminder_id)
    return ReminderOut.model_validate(row)


@router.delete("/{reminder_id}", status_code=204)
def delete_one_reminder(reminder_id: int, session: SessionDep) -> None:
    if not delete_reminder(session, reminder_id):
        raise _not_found(reminder_id)
