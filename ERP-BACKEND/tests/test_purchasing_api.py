"""Regression tests for the purchasing receipt API transaction boundary."""

from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.api.purchasing import receive_purchase
from app.core.errors import ForbiddenError, NotFoundError
from app.schemas.catalog import ReceiveLine, ReceivePurchaseRequest


@pytest.mark.asyncio
async def test_receipt_validates_business_branch_and_commits(monkeypatch):
    business_id, branch_id, warehouse_id, product_id = [uuid4() for _ in range(4)]
    session = AsyncMock()
    session.scalar.return_value = MagicMock(id=branch_id)
    receive = AsyncMock(return_value=Decimal("25.00"))
    monkeypatch.setattr("app.api.purchasing.receive_purchase_lines", receive)

    payload = ReceivePurchaseRequest(
        branch_id=branch_id,
        warehouse_id=warehouse_id,
        lines=[
            ReceiveLine(
                product_id=product_id,
                quantity=Decimal("5"),
                unit_cost=Decimal("5"),
            )
        ],
    )
    response = await receive_purchase(
        payload,
        {"business_id": str(business_id), "branch_id": str(branch_id)},
        session,
        {},
    )

    assert response.total_value == "25.00"
    assert response.lines_received == 1
    receive.assert_awaited_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_receipt_rejects_branch_outside_token_scope_before_database_access():
    session = AsyncMock()
    payload = ReceivePurchaseRequest(
        branch_id=uuid4(),
        warehouse_id=uuid4(),
        lines=[ReceiveLine(product_id=uuid4(), quantity=Decimal("1"), unit_cost=Decimal("1"))],
    )

    with pytest.raises(ForbiddenError, match="Branch access denied"):
        await receive_purchase(
            payload,
            {"business_id": str(uuid4()), "branch_id": str(uuid4())},
            session,
            {},
        )

    session.scalar.assert_not_awaited()
    session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_receipt_rejects_branch_not_owned_by_business():
    session = AsyncMock()
    session.scalar.return_value = None
    payload = ReceivePurchaseRequest(
        branch_id=uuid4(),
        warehouse_id=uuid4(),
        lines=[ReceiveLine(product_id=uuid4(), quantity=Decimal("1"), unit_cost=Decimal("1"))],
    )

    with pytest.raises(NotFoundError, match="Branch is unavailable"):
        await receive_purchase(
            payload,
            {"business_id": str(uuid4())},
            session,
            {},
        )

    session.commit.assert_not_awaited()
