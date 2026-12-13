"""HTTP endpoints for the overview: debt snapshots.

Owner: Apollo Brown.

POST /api/overview/ reads the purchases and payments already in the database,
works out the debt still owed (bnpl.overview.service), and stores it as a row
of overview_snapshots. GET /api/overview/ lists the stored snapshots. GET, PUT
and DELETE /api/overview/{snapshot_id} read one snapshot, work it out again
from the current purchases and payments, and delete it. Amounts in the JSON
are decimal strings, for example "100.00", never floats.
"""

import json  # the breakdowns come out of the table as JSON text
from datetime import date  # the day of a snapshot
from decimal import Decimal  # money, never float
from typing import Annotated  # lets us name the session dependency

from fastapi import APIRouter, Depends, HTTPException  # routes, injection, errors
from pydantic import BaseModel, field_serializer  # request and response shapes
from sqlalchemy.orm import Session  # the database session type

from bnpl.db import get_session  # one session per request
from bnpl.overview.service import (  # the logic lives in the service
    create_snapshot,  # POST
    delete_snapshot,  # DELETE
    get_snapshot,  # GET one
    list_snapshots,  # GET the list
    update_snapshot,  # PUT
)  # end of the service imports
from bnpl.overview.tables import OverviewSnapshotRow  # the row type we turn into JSON

router = APIRouter(prefix="/api/overview", tags=["overview"])  # every route under here
SessionDep = Annotated[Session, Depends(get_session)]  # "give me a session"


class SnapshotIn(BaseModel):  # body of POST and PUT
    """Body of POST and PUT /api/overview/. Leave taken_on out to use today."""

    taken_on: date | None = None  # optional, today when left out


class SnapshotOut(BaseModel):  # what the API sends back
    """A stored snapshot, as the API returns it."""

    id: int  # the snapshot's id
    taken_on: date  # the day it was worked out for
    total_outstanding: Decimal  # the total debt still owed
    by_provider: dict[str, Decimal]  # debt per provider
    by_month: dict[str, Decimal]  # debt per due month

    @field_serializer("total_outstanding")  # how the total goes into JSON
    def serialize_total(self, value: Decimal) -> str:  # Decimal in, string out
        return str(value)  # "100.00", not 100.0

    @field_serializer("by_provider", "by_month")  # how the breakdowns go into JSON
    # same idea, for every amount in the dict
    def serialize_breakdown(self, value: dict[str, Decimal]) -> dict[str, str]:
        return {key: str(amount) for key, amount in value.items()}  # amounts as text


def _to_out(row: OverviewSnapshotRow) -> SnapshotOut:  # table row -> API shape
    return SnapshotOut(  # build the response
        id=row.id,  # same id
        taken_on=row.taken_on,  # same day
        total_outstanding=row.total_outstanding,  # already a Decimal
        # JSON text back to a dict of Decimals, per provider
        by_provider={k: Decimal(v) for k, v in json.loads(row.by_provider).items()},
        # same for the months
        by_month={k: Decimal(v) for k, v in json.loads(row.by_month).items()},
    )  # end of the response


def _not_found(snapshot_id: int) -> HTTPException:  # one 404 message for all routes
    # the error the routes raise when the id doesn't exist
    return HTTPException(status_code=404, detail=f"there is no snapshot {snapshot_id}")


@router.post("/", status_code=201, response_model=SnapshotOut)  # create
# work out the debt now and store it
def create_one_snapshot(body: SnapshotIn, session: SessionDep) -> SnapshotOut:
    try:  # the maths can refuse inconsistent data
        row = create_snapshot(session, body.taken_on or date.today())  # store it
    except ValueError as error:  # the totals didn't match
        raise HTTPException(status_code=400, detail=str(error)) from error  # 400
    return _to_out(row)  # send it back


@router.get("/", response_model=list[SnapshotOut])  # read all
def list_all_snapshots(session: SessionDep) -> list[SnapshotOut]:  # every snapshot
    return [_to_out(row) for row in list_snapshots(session)]  # each one as JSON


@router.get("/{snapshot_id}", response_model=SnapshotOut)  # read one
# one snapshot by id
def get_one_snapshot(snapshot_id: int, session: SessionDep) -> SnapshotOut:
    row = get_snapshot(session, snapshot_id)  # look it up
    if row is None:  # not there
        raise _not_found(snapshot_id)  # 404
    return _to_out(row)  # send it back


@router.put("/{snapshot_id}", response_model=SnapshotOut)  # update
def update_one_snapshot(  # recalculate one snapshot
    snapshot_id: int,  # which snapshot
    body: SnapshotIn,  # its new day, or today
    session: SessionDep,  # the database session
) -> SnapshotOut:  # the updated snapshot
    try:  # the maths can refuse inconsistent data
        # redo the numbers with the purchases and payments as they are now
        row = update_snapshot(session, snapshot_id, body.taken_on or date.today())
    except ValueError as error:  # the totals didn't match
        raise HTTPException(status_code=400, detail=str(error)) from error  # 400
    if row is None:  # no snapshot with that id
        raise _not_found(snapshot_id)  # 404
    return _to_out(row)  # send it back


@router.delete("/{snapshot_id}", status_code=204)  # delete
def delete_one_snapshot(snapshot_id: int, session: SessionDep) -> None:  # 204 = ok
    if not delete_snapshot(session, snapshot_id):  # nothing to delete
        raise _not_found(snapshot_id)  # 404
