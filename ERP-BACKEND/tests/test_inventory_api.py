from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from app.api.inventory import create_inventory_transfer
from app.core.errors import ForbiddenError, NotFoundError
from app.schemas.inventory import TransferStockRequest


def _result(items):
    result = MagicMock()
    result.scalars.return_value.all.return_value = items
    return result


@pytest.mark.asyncio
async def test_transfer_endpoint_checks_scope_and_commits_atomically(monkeypatch):
    branch_id, source_id, destination_id, product_id = [uuid4() for _ in range(4)]
    business_id = uuid4()
    source = MagicMock(id=source_id, quantity=Decimal("6"))
    destination = MagicMock(id=destination_id, quantity=Decimal("4"))
    product = MagicMock(id=product_id)
    session = AsyncMock()
    session.execute.return_value = _result(
        [MagicMock(id=source_id), MagicMock(id=destination_id)]
    )
    session.scalar.return_value = product
    transfer = AsyncMock(return_value=(source, destination))
    monkeypatch.setattr("app.api.inventory.transfer_stock", transfer)

    payload = TransferStockRequest(
        branch_id=branch_id,
        source_warehouse_id=source_id,
        destination_warehouse_id=destination_id,
        product_id=product_id,
        quantity=Decimal("2"),
        unit_cost=Decimal("5"),
    )
    response = await create_inventory_transfer(
        payload,
        {"business_id": str(business_id), "branch_id": str(branch_id)},
        session,
        {},
    )

    assert response.source_quantity == "6"
    assert response.destination_quantity == "4"
    transfer.assert_awaited_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_transfer_endpoint_rejects_out_of_scope_branch_before_database_access():
    session = AsyncMock()
    payload = TransferStockRequest(
        branch_id=uuid4(),
        source_warehouse_id=uuid4(),
        destination_warehouse_id=uuid4(),
        product_id=uuid4(),
        quantity=Decimal("1"),
    )
    with pytest.raises(ForbiddenError, match="Branch access denied"):
        await create_inventory_transfer(
            payload,
            {"business_id": str(uuid4()), "branch_id": str(uuid4())},
            session,
            {},
        )
    session.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_transfer_endpoint_rejects_warehouse_outside_branch():
    branch_id = uuid4()
    session = AsyncMock()
    session.execute.return_value = _result([])
    payload = TransferStockRequest(
        branch_id=branch_id,
        source_warehouse_id=uuid4(),
        destination_warehouse_id=uuid4(),
        product_id=uuid4(),
        quantity=Decimal("1"),
    )
    with pytest.raises(NotFoundError, match="warehouses"):
        await create_inventory_transfer(
            payload,
            {"business_id": str(uuid4())},
            session,
            {},
        )
    session.scalar.assert_not_awaited()
    session.commit.assert_not_awaited()
