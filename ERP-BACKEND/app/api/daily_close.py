"""Tenant-scoped read-only daily sales reconciliation endpoint."""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import Claims
from app.core.authorization import permission_dependency
from app.core.errors import ForbiddenError, NotFoundError, ValidationError
from app.db.session import get_db_session
from app.models.identity import Branch
from app.schemas.daily_close import DailyCloseResponse
from app.services.daily_close import business_day_bounds, get_daily_sales_summary

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/daily-close", response_model=DailyCloseResponse)
async def daily_close(
    claims: Claims,
    branch_id: UUID,
    business_date: date,
    timezone: str = Query(default="Asia/Yangon", min_length=1, max_length=64),
    session: AsyncSession = Depends(get_db_session),
    _auth: dict = Depends(permission_dependency("reports.daily_close.view")),
) -> DailyCloseResponse:
    """Return a read-only daily sales/collections snapshot for one authorized branch."""
    business_id = UUID(claims["business_id"])
    claim_branch = claims.get("branch_id")
    if claim_branch and str(branch_id) != str(claim_branch):
        raise ForbiddenError("Branch access denied")

    branch = await session.scalar(
        select(Branch).where(
            Branch.id == branch_id,
            Branch.business_id == business_id,
            Branch.active.is_(True),
        )
    )
    if branch is None:
        raise NotFoundError("Branch is unavailable in this business")

    try:
        start_utc, end_utc = business_day_bounds(business_date, timezone)
    except ValueError as exc:
        raise ValidationError("timezone must be a valid IANA timezone") from exc

    summary = await get_daily_sales_summary(
        session,
        business_id=business_id,
        branch_id=branch_id,
        start_utc=start_utc,
        end_utc=end_utc,
    )
    return DailyCloseResponse(
        business_date=business_date,
        timezone=timezone,
        **summary,
    )
