"""Concurrency-safe inventory primitives.

The service owns stock mutations so POS and inventory workflows can share one
transaction boundary. Callers must commit or roll back the supplied session.
"""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import InsufficientStockError, ValidationError
from app.db.base import utcnow
from app.models.erp import StockBalance, StockMovement


async def adjust_stock(
    session: AsyncSession,
    *,
    warehouse_id: UUID,
    product_id: UUID,
    quantity_delta: Decimal,
    movement_type: str,
    unit_cost: Decimal = Decimal("0"),
    reference_type: str | None = None,
    reference_id: UUID | None = None,
) -> StockBalance:
    """Atomically adjust one warehouse/product balance using a row lock."""
    if quantity_delta == 0:
        raise ValidationError("quantity_delta must not be zero")

    result = await session.execute(
        select(StockBalance)
        .where(
            StockBalance.warehouse_id == warehouse_id,
            StockBalance.product_id == product_id,
        )
        .with_for_update()
    )
    balance = result.scalar_one_or_none()
    if balance is None:
        if quantity_delta < 0:
            raise InsufficientStockError("No stock balance exists")
        balance = StockBalance(
            warehouse_id=warehouse_id,
            product_id=product_id,
            quantity=Decimal("0"),
            updated_at=utcnow(),
        )
        session.add(balance)
        await session.flush()

    new_quantity = balance.quantity + quantity_delta
    if new_quantity < 0:
        raise InsufficientStockError("Insufficient stock")

    balance.quantity = new_quantity
    balance.updated_at = utcnow()
    session.add(
        StockMovement(
            warehouse_id=warehouse_id,
            product_id=product_id,
            movement_type=movement_type,
            quantity_delta=quantity_delta,
            unit_cost=unit_cost,
            reference_type=reference_type,
            reference_id=reference_id,
            created_at=utcnow(),
        )
    )
    return balance


async def transfer_stock(
    session: AsyncSession,
    *,
    source_warehouse_id: UUID,
    destination_warehouse_id: UUID,
    product_id: UUID,
    quantity: Decimal,
    unit_cost: Decimal = Decimal("0"),
    reference_id: UUID | None = None,
) -> tuple[StockBalance, StockBalance]:
    """Move stock between warehouses and append a balanced movement pair.

    The caller must validate that both warehouses and the product belong to
    the authorized business/branch, and must commit or roll back the supplied
    session. No commit is performed here.

    Existing balance rows are locked in deterministic warehouse-ID order to
    reduce deadlocks when concurrent transfers move the same product in
    opposite directions. A missing destination balance is initialized at
    zero and flushed before either balance is changed.
    """
    if source_warehouse_id == destination_warehouse_id:
        raise ValidationError("Source and destination warehouses must differ")
    if quantity <= 0:
        raise ValidationError("Transfer quantity must be positive")
    if unit_cost < 0:
        raise ValidationError("Transfer unit cost cannot be negative")

    balances: dict[UUID, StockBalance | None] = {}
    for warehouse_id in sorted(
        (source_warehouse_id, destination_warehouse_id), key=str
    ):
        result = await session.execute(
            select(StockBalance)
            .where(
                StockBalance.warehouse_id == warehouse_id,
                StockBalance.product_id == product_id,
            )
            .with_for_update()
        )
        balances[warehouse_id] = result.scalar_one_or_none()

    source = balances[source_warehouse_id]
    if source is None or source.quantity < quantity:
        raise InsufficientStockError("Insufficient stock in source warehouse")

    destination = balances[destination_warehouse_id]
    if destination is None:
        destination = StockBalance(
            warehouse_id=destination_warehouse_id,
            product_id=product_id,
            quantity=Decimal("0"),
            updated_at=utcnow(),
        )
        session.add(destination)
        await session.flush()

    now = utcnow()
    source.quantity -= quantity
    source.updated_at = now
    destination.quantity += quantity
    destination.updated_at = now

    session.add_all(
        [
            StockMovement(
                warehouse_id=source_warehouse_id,
                product_id=product_id,
                movement_type="transfer_out",
                quantity_delta=-quantity,
                unit_cost=unit_cost,
                reference_type="warehouse_transfer",
                reference_id=reference_id,
                created_at=now,
            ),
            StockMovement(
                warehouse_id=destination_warehouse_id,
                product_id=product_id,
                movement_type="transfer_in",
                quantity_delta=quantity,
                unit_cost=unit_cost,
                reference_type="warehouse_transfer",
                reference_id=reference_id,
                created_at=now,
            ),
        ]
    )
    return source, destination
