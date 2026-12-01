"""Warehouse inventory transfer API with tenant and branch isolation."""

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import Claims
from app.core.authorization import permission_dependency
from app.core.errors import ForbiddenError, NotFoundError
from app.db.session import get_db_session
from app.models.erp import Product, Warehouse
from app.schemas.inventory import TransferStockRequest, TransferStockResponse
from app.services.inventory import transfer_stock

router = APIRouter(prefix="/inventory", tags=["inventory"])


@router.post("/transfers", response_model=TransferStockResponse, status_code=201)
async def create_inventory_transfer(
    payload: TransferStockRequest,
    claims: Claims,
    session: AsyncSession = Depends(get_db_session),
    _auth: dict = Depends(permission_dependency("inventory.transfer")),
) -> TransferStockResponse:
    """Transfer stock between active warehouses in one authorized branch."""
    claim_branch = claims.get("branch_id")
    if claim_branch and str(payload.branch_id) != str(claim_branch):
        raise ForbiddenError("Branch access denied")

    warehouse_result = await session.execute(
        select(Warehouse).where(
            Warehouse.id.in_(
                [payload.source_warehouse_id, payload.destination_warehouse_id]
            ),
            Warehouse.branch_id == payload.branch_id,
            Warehouse.active.is_(True),
        )
    )
    warehouses = {item.id for item in warehouse_result.scalars().all()}
    if warehouses != {
        payload.source_warehouse_id,
        payload.destination_warehouse_id,
    }:
        raise NotFoundError("One or both warehouses are unavailable in this branch")

    product = await session.scalar(
        select(Product).where(
            Product.id == payload.product_id,
            Product.business_id == UUID(claims["business_id"]),
            Product.branch_id == payload.branch_id,
            Product.active.is_(True),
        )
    )
    if product is None:
        raise NotFoundError("Product is unavailable in this business branch")

    source, destination = await transfer_stock(
        session,
        source_warehouse_id=payload.source_warehouse_id,
        destination_warehouse_id=payload.destination_warehouse_id,
        product_id=payload.product_id,
        quantity=payload.quantity,
        unit_cost=payload.unit_cost,
    )
    await session.commit()
    return TransferStockResponse(
        product_id=payload.product_id,
        source_warehouse_id=payload.source_warehouse_id,
        destination_warehouse_id=payload.destination_warehouse_id,
        transferred_quantity=str(payload.quantity),
        source_quantity=str(source.quantity),
        destination_quantity=str(destination.quantity),
    )
