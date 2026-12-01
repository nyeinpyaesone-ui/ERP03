"""Purchase receiving service regression tests."""

from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from app.core.errors import SaleValidationError
from app.services.receiving import receive_purchase_lines


def _product_result(products):
    result = MagicMock()
    result.scalars.return_value.all.return_value = products
    return result


@pytest.mark.asyncio
async def test_receiving_rolls_weighted_average_cost_and_returns_purchase_value(monkeypatch):
    business_id, branch_id, warehouse_id, product_id = [uuid4() for _ in range(4)]
    product = MagicMock(id=product_id, cost_price=Decimal("10.00"))
    session = AsyncMock()
    session.execute.return_value = _product_result([product])
    session.scalar.return_value = MagicMock(id=warehouse_id)
    balance = MagicMock(quantity=Decimal("10"))
    adjust = AsyncMock(return_value=balance)
    monkeypatch.setattr("app.services.receiving.adjust_stock", adjust)

    total = await receive_purchase_lines(
        session,
        business_id=business_id,
        branch_id=branch_id,
        warehouse_id=warehouse_id,
        lines=[(product_id, Decimal("5"), Decimal("20"))],
    )

    assert total == Decimal("100")
    assert product.cost_price == Decimal("15.00")
    adjust.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lines",
    [
        [],
        [(uuid4(), Decimal("0"), Decimal("10"))],
        [(uuid4(), Decimal("1"), Decimal("-1"))],
    ],
)
async def test_receiving_rejects_empty_or_invalid_lines_before_database_access(lines):
    session = AsyncMock()

    with pytest.raises(SaleValidationError):
        await receive_purchase_lines(
            session,
            business_id=uuid4(),
            branch_id=uuid4(),
            warehouse_id=uuid4(),
            lines=lines,
        )

    session.execute.assert_not_awaited()
    session.scalar.assert_not_awaited()


@pytest.mark.asyncio
async def test_receiving_rejects_products_outside_tenant_or_branch():
    session = AsyncMock()
    session.execute.return_value = _product_result([])

    with pytest.raises(SaleValidationError, match="products are invalid"):
        await receive_purchase_lines(
            session,
            business_id=uuid4(),
            branch_id=uuid4(),
            warehouse_id=uuid4(),
            lines=[(uuid4(), Decimal("1"), Decimal("5"))],
        )

    session.scalar.assert_not_awaited()


@pytest.mark.asyncio
async def test_receiving_rejects_invalid_warehouse():
    product_id = uuid4()
    product = MagicMock(id=product_id, cost_price=Decimal("5.00"))
    session = AsyncMock()
    session.execute.return_value = _product_result([product])
    session.scalar.return_value = None

    with pytest.raises(SaleValidationError, match="Warehouse is not valid"):
        await receive_purchase_lines(
            session,
            business_id=uuid4(),
            branch_id=uuid4(),
            warehouse_id=uuid4(),
            lines=[(product_id, Decimal("1"), Decimal("5"))],
        )
