
"""API endpoints for BNPL providers.

Owner: Carolina Romo.
"""

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from bnpl.db import get_session
from bnpl.providers.tables import ProviderRow

router = APIRouter(prefix="/api/providers", tags=["providers"])
SessionDep = Annotated[Session, Depends(get_session)]


class ProviderIn(BaseModel):
    name: str
    installments: int
    interval_days: int
    late_fee_rule: str
    fixed_fee: Decimal


@router.post("/", status_code=201)
def create_provider(body: ProviderIn, session: SessionDep):
    
    provider = ProviderRow(
        name=body.name,
        installments=body.installments,
        interval_days=body.interval_days,
        late_fee_rule=body.late_fee_rule,
        fixed_fee=body.fixed_fee,
    )

    session.add(provider)
    session.commit()
    session.refresh(provider)

    return {"id": provider.id, "name": provider.name}



@router.get("/")
def list_providers(session: SessionDep):
    providers = session.scalars(select(ProviderRow)).all()

    return [
        {
            "id": provider.id,
            "name": provider.name,
            "installments": provider.installments,
            "interval_days": provider.interval_days,
            "late_fee_rule": provider.late_fee_rule,
            "fixed_fee": str(provider.fixed_fee),
        }
        for provider in providers
    ]




