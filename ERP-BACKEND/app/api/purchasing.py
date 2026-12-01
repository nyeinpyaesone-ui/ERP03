"""Purchase receiving endpoint with tenant-safe scope and atomic commit."""

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import Claims
from app.core.authorization import permission_dependency
from app.core.errors import ForbiddenError, NotFoundError
from app.db.session import get_db_session
from app.models.identity import Branch
from app.schemas.catalog import ReceivePurchaseRequest, ReceivePurchaseResponse
from app.services.receiving import receive_purchase_lines

router = APIRouter(prefix="/purchases", tags=["purchasing"])


@router.post("/receipts", response_model=ReceivePurchaseResponse, status_code=201)
async def receive_purchase(
    payload: ReceivePurchaseRequest,
    claims: Claims,
    session: AsyncSession = Depends(get_db_session),
    _auth: dict = Depends(permission_dependency("purchases.receive")),
) -> ReceivePurchaseResponse:
    """Receive stock only into an active branch owned by the authenticated business.

    The service performs all stock/cost mutations in the supplied session.
    This endpoint is the transaction boundary and commits only after every
    line has been validated and applied successfully.
    """
    business_id = UUID(claims["business_id"])
    claim_branch = claims.get("branch_id")
    if claim_branch and str(payload.branch_id) != str(claim_branch):
        raise ForbiddenError("Branch access denied")

    branch = await session.scalar(
        select(Branch).where(
            Branch.id == payload.branch_id,
            Branch.business_id == business_id,
            Branch.active.is_(True),
        )
    )
    if branch is None:
        raise NotFoundError("Branch is unavailable in this business")

    total_value = await receive_purchase_lines(
        session,
        business_id=business_id,
        branch_id=payload.branch_id,
        warehouse_id=payload.warehouse_id,
        lines=[(line.product_id, line.quantity, line.unit_cost) for line in payload.lines],
    )
    await session.commit()
    return ReceivePurchaseResponse(total_value=str(total_value), lines_received=len(payload.lines))
