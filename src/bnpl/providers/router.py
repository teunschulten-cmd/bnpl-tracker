
"""API endpoints for BNPL providers.

Owner: Carolina Romo.
"""

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from bnpl.db import get_session
from bnpl.providers.service import calculate_plan_duration
from bnpl.providers.tables import ProviderRow

router = APIRouter(prefix="/api/providers", tags=["providers"])
SessionDep = Annotated[Session, Depends(get_session)]


class ProviderIn(BaseModel):
    name: str
    instalments: int = Field(ge=1)
    interval_days: int = Field(ge=1)
    late_fee_rule: str
    fixed_fee: Decimal = Field(ge=0, decimal_places=2)


@router.post("/", status_code=201)
def create_provider(body: ProviderIn, session: SessionDep):
    
    provider = ProviderRow(
        name=body.name,
        instalments=body.instalments,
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
            "instalments": provider.instalments,
            "interval_days": provider.interval_days,
            "late_fee_rule": provider.late_fee_rule,
            "fixed_fee": str(provider.fixed_fee),
        }
        for provider in providers
    ]


@router.get("/{provider_id}")
def get_one_provider(provider_id: int, session: SessionDep):
    provider = session.get(ProviderRow, provider_id)

    if provider is None:
        raise HTTPException(
            status_code=404,
            detail=f"Provider {provider_id} not found"
        )

    return {
        "id": provider.id,
        "name": provider.name,
        "instalments": provider.instalments,
        "interval_days": provider.interval_days,
        "late_fee_rule": provider.late_fee_rule,
        "fixed_fee": provider.fixed_fee,
    }



@router.put("/{provider_id}")
def update_provider(
    provider_id: int,
    body: ProviderIn,
    session: SessionDep,
):
    provider = session.get(ProviderRow, provider_id)

    if provider is None:
        raise HTTPException(
            status_code=404,
            detail=f"Provider {provider_id} not found",
        )

    provider.name = body.name
    provider.instalments = body.instalments
    provider.interval_days = body.interval_days
    provider.late_fee_rule = body.late_fee_rule
    provider.fixed_fee = body.fixed_fee

    session.commit()
    session.refresh(provider)

    return {
        "id": provider.id,
        "name": provider.name,
        "instalments": provider.instalments,
        "interval_days": provider.interval_days,
        "late_fee_rule": provider.late_fee_rule,
        "fixed_fee": str(provider.fixed_fee),
    }



@router.delete("/{provider_id}", status_code=204)
def delete_provider(provider_id: int, session: SessionDep):
    provider = session.get(ProviderRow, provider_id)

    if provider is None:
        raise HTTPException(
            status_code=404,
            detail=f"Provider {provider_id} not found",
        )

    session.delete(provider)
    session.commit()


@router.get("/{provider_id}/duration")
def get_provider_duration(provider_id: int, session: SessionDep):
    provider = session.get(ProviderRow, provider_id)

    if provider is None:
        raise HTTPException(
            status_code=404,
            detail=f"Provider {provider_id} not found",
        )

    total_days = calculate_plan_duration(
        provider.instalments,
        provider.interval_days,
    )

    return {
        "provider_id": provider.id,
        "provider_name": provider.name,
        "total_duration_days": total_days,
    }




