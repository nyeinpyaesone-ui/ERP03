"""Endpoint-level regression tests for tenant and branch scope propagation."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.catalog import list_products
from app.api.purchasing import receive_purchase
from app.core.pagination import Page


@pytest.mark.asyncio
async def test_catalog_list_endpoint_passes_verified_branch_scope(monkeypatch):
    business_id = uuid4()
    branch_id = uuid4()
    session = object()
    service = AsyncMock(
        return_value=Page(items=[], limit=50, offset=0, total=0)
    )
    monkeypatch.setattr("app.api.catalog.catalog.list_products", service)

    response = await list_products(
        claims={"business_id": str(business_id), "branch_id": str(branch_id)},
        session=session,
        search=None,
        include_inactive=False,
        limit=50,
        offset=0,
        _auth={},
    )

    assert response.total == 0
    assert service.await_args.kwargs["business_id"] == business_id
    assert service.await_args.kwargs["branch_id"] == branch_id


@pytest.mark.asyncio
async def test_purchase_receipt_endpoint_rejects_a_different_claimed_branch(monkeypatch):
    allowed_branch = uuid4()
    payload = SimpleNamespace(
        branch_id=uuid4(),
        warehouse_id=uuid4(),
        lines=[],
    )
    service = AsyncMock()
    monkeypatch.setattr("app.api.purchasing.receive_purchase_lines", service)

    with pytest.raises(HTTPException) as error:
        await receive_purchase(
            payload=payload,
            claims={"business_id": str(uuid4()), "branch_id": str(allowed_branch)},
            session=object(),
            _auth={},
        )

    assert error.value.status_code == 403
    assert error.value.detail == "Branch access denied"
    service.assert_not_awaited()
