"""Integration coverage for cashier-facing POS workflows."""

from decimal import Decimal
from uuid import UUID
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select

from app.db.session import SessionFactory
from app.main import app
from app.models.erp import Product, StockBalance
from app.models.finance import JournalEntry, JournalLine
from app.services.bootstrap import bootstrap_business

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_cashier_catalog_checkout_and_receipt_round_trip():
    async with SessionFactory() as session, session.begin():
        business, branch, warehouse, user = await bootstrap_business(
            session,
            business_name="POS Business",
            business_code=f"POS-{uuid4().hex[:8]}",
            branch_name="Main",
            branch_code="MAIN",
            owner_email=f"{uuid4().hex}@example.com",
            owner_password="Correct-Horse-123",
            owner_name="Owner",
        )

    async with SessionFactory() as session, session.begin():
        product = Product(
            business_id=business.id,
            branch_id=branch.id,
            sku=f"SKU-{uuid4().hex[:8]}",
            barcode="1234567890123",
            name="POS Test Item",
            sale_price=Decimal("25.00"),
            cost_price=Decimal("10.00"),
            active=True,
        )
        session.add(product)
        await session.flush()
        session.add(
            StockBalance(
                warehouse_id=warehouse.id,
                product_id=product.id,
                quantity=Decimal("4"),
            )
        )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        login = await client.post(
            "/api/v1/auth/login",
            json={
                "business_code": business.code,
                "email": user.email,
                "password": "Correct-Horse-123",
            },
        )
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        catalog = await client.get(
            "/api/v1/pos/catalog",
            params={
                "branch_id": str(branch.id),
                "warehouse_id": str(warehouse.id),
                "barcode": "1234567890123",
            },
            headers=headers,
        )
        assert catalog.status_code == 200
        assert catalog.json()[0]["available_quantity"] == "4.000"

        checkout = await client.post(
            "/api/v1/pos/checkout",
            headers={
                **headers,
                "X-Idempotency-Key": f"pos-{uuid4().hex}",
            },
            json={
                "branch_id": str(branch.id),
                "warehouse_id": str(warehouse.id),
                "currency": "MMK",
                "lines": [
                    {"product_id": str(product.id), "quantity": "2"}
                ],
                "payments": [
                    {
                        "method": "cash",
                        "amount": "50.00",
                        "currency": "MMK",
                    }
                ],
            },
        )
        assert checkout.status_code == 201, checkout.text

        async with SessionFactory() as session:
            journal = await session.scalar(
                select(JournalEntry).where(
                    JournalEntry.business_id == business.id,
                    JournalEntry.source_type == "pos_sale",
                    JournalEntry.source_id == UUID(checkout.json()["invoice_id"]),
                )
            )
            assert journal is not None
            totals = (
                await session.execute(
                    select(
                        func.sum(JournalLine.debit),
                        func.sum(JournalLine.credit),
                    ).where(JournalLine.entry_id == journal.id)
                )
            ).one()
            assert totals[0] == totals[1] == Decimal("70.00")

        receipt = await client.get(
            f"/api/v1/pos/receipts/{checkout.json()['invoice_id']}",
            params={"branch_id": str(branch.id)},
            headers=headers,
        )
        assert receipt.status_code == 200, receipt.text
        assert receipt.json()["total"] == "50.00"
        assert receipt.json()["paid"] == "50.00"
        assert receipt.json()["lines"][0]["name"] == "POS Test Item"
        assert receipt.json()["payments"][0]["method"] == "cash"
