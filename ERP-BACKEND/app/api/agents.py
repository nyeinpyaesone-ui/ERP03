"""Authenticated, tenant-scoped agent event ingestion and status APIs."""
from __future__ import annotations

import json
import re
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import Claims
from app.core.authorization import permission_dependency
from app.db.session import get_db_session
from app.models.operations import Operation
from app.services.orchestration import OperationService

router = APIRouter(prefix="/agents", tags=["agent automation"])
_KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$")


class AgentEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_name: str = Field(min_length=1, max_length=80)
    event_data: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_payload_size(self) -> "AgentEventRequest":
        try:
            encoded = json.dumps(self.event_data, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError):
            raise ValueError("event_data must contain finite JSON values only") from None
        if len(encoded.encode("utf-8")) > 16_384:
            raise ValueError("event_data exceeds the 16 KiB limit")
        return self


class AgentEventAccepted(BaseModel):
    operation_id: str
    status: str
    replayed: bool


class AgentEventStatus(BaseModel):
    operation_id: str
    event_name: str
    status: str
    result: dict[str, Any] | None = None
    error_code: str | None = None


def _tenant_ids(claims: dict) -> tuple[UUID, UUID | None]:
    try:
        business_id = UUID(claims["business_id"])
        branch_id = UUID(claims["branch_id"]) if claims.get("branch_id") else None
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(status_code=401, detail="Invalid tenant claims") from exc
    return business_id, branch_id


@router.post(
    "/events",
    response_model=AgentEventAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def submit_agent_event(
    payload: AgentEventRequest,
    claims: Claims,
    request: Request,
    x_idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=8, max_length=128),
    session: AsyncSession = Depends(get_db_session),
    _auth: dict = Depends(permission_dependency("agent.events.execute")),
) -> AgentEventAccepted:
    """Persist an event and return immediately; execution happens in a worker."""
    from app.agents.runtime import SUPPORTED_EVENTS

    if x_idempotency_key and not _KEY_PATTERN.fullmatch(x_idempotency_key):
        raise HTTPException(status_code=422, detail="Invalid X-Idempotency-Key")
    if payload.event_name not in SUPPORTED_EVENTS:
        raise HTTPException(status_code=422, detail="Unsupported event_name")

    business_id, branch_id = _tenant_ids(claims)
    operation_id = f"agent-event:{business_id}:{x_idempotency_key}"
    async with session.begin():
        service = OperationService(session)
        existing = await service.get_operation(operation_id)
        operation = await service.create_operation(
            operation_id=operation_id,
            operation_type="agent.event.evaluate",
            business_id=business_id,
            branch_id=branch_id,
            payload={
                "event_name": payload.event_name,
                "event_data": payload.event_data,
                "request_id": getattr(request.state, "request_id", None),
            },
            max_retries=3,
        )
        replayed = existing is not None
        response = AgentEventAccepted(
            operation_id=operation.operation_id,
            status=operation.state.value,
            replayed=replayed,
        )
    return response


@router.get("/events/{operation_id}", response_model=AgentEventStatus)
async def get_agent_event_status(
    operation_id: str,
    claims: Claims,
    session: AsyncSession = Depends(get_db_session),
    _auth: dict = Depends(permission_dependency("agent.events.execute")),
) -> AgentEventStatus:
    business_id, branch_id = _tenant_ids(claims)
    statement = select(Operation).where(
        Operation.operation_id == operation_id,
        Operation.business_id == business_id,
        Operation.operation_type == "agent.event.evaluate",
    )
    if branch_id is not None:
        statement = statement.where(Operation.branch_id == branch_id)
    operation = await session.scalar(statement)
    if operation is None:
        raise HTTPException(status_code=404, detail="Agent event not found")
    return AgentEventStatus(
        operation_id=operation.operation_id,
        event_name=str(operation.payload_json.get("event_name", "")),
        status=operation.state.value,
        result=operation.result_json,
        error_code=operation.error_code,
    )
