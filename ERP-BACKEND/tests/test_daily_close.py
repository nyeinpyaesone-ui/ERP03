"""Daily close report scope and business-timezone regression tests."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from app.api.daily_close import daily_close
from app.core.errors import ForbiddenError, NotFoundError, ValidationError
from app.services.daily_close import business_day_bounds, get_daily_sales_summary


def test_business_day_bounds_respect_asia_yangon_offset():
    start, end = business_day_bounds(date(2026, 12, 2), "Asia/Yangon")
    assert start == datetime(2026, 12, 1, 17, 30, tzinfo=UTC)
    assert end - start == timedelta(days=1)


def test_business_day_bounds_handle_dst_transition():
    start, end = business_day_bounds(date(2026, 3, 8), "America/New_York")
    assert start.tzinfo == UTC
    assert end.tzinfo == UTC
    assert end - start == timedelta(hours=23)


@pytest.mark.asyncio
async def test_daily_close_enforces_claim_branch_before_database_access():
    session = AsyncMock()
    with pytest.raises(ForbiddenError, match="Branch access denied"):
        await daily_close(
            claims={"business_id": str(uuid4()), "branch_id": str(uuid4())},
            branch_id=uuid4(),
            business_date=date(2026, 12, 2),
            timezone="Asia/Yangon",
            session=session,
            _auth={},
        )
    session.scalar.assert_not_awaited()


@pytest.mark.asyncio
async def test_daily_close_rejects_branch_outside_business():
    session = AsyncMock()
    session.scalar.return_value = None
    with pytest.raises(NotFoundError):
        await daily_close(
            claims={"business_id": str(uuid4())},
            branch_id=uuid4(),
            business_date=date(2026, 12, 2),
            timezone="Asia/Yangon",
            session=session,
            _auth={},
        )


@pytest.mark.asyncio
async def test_daily_close_rejects_invalid_timezone(monkeypatch):
    session = AsyncMock()
    session.scalar.return_value = MagicMock()
    with pytest.raises(ValidationError, match="IANA timezone"):
        await daily_close(
            claims={"business_id": str(uuid4())},
            branch_id=uuid4(),
            business_date=date(2026, 12, 2),
            timezone="Not/A_Real_Zone",
            session=session,
            _auth={},
        )


@pytest.mark.asyncio
async def test_daily_sales_summary_keeps_collection_currencies_separate():
    invoice_result = MagicMock()
    invoice_result.one.return_value = (2, Decimal("300.00"), Decimal("120.00"))
    payment_result = MagicMock()
    payment_result.all.return_value = [
        ("cash", Decimal("80.00"), "MMK"),
        ("kbzpay", Decimal("20.00"), "MMK"),
        ("card", Decimal("50.00"), "USD"),
    ]
    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[invoice_result, payment_result])

    summary = await get_daily_sales_summary(
        session,
        business_id=uuid4(),
        branch_id=uuid4(),
        start_utc=datetime(2026, 12, 1, tzinfo=UTC),
        end_utc=datetime(2026, 12, 2, tzinfo=UTC),
    )

    assert summary["invoice_count"] == 2
    assert summary["gross_sales"] == "300.00"
    assert summary["invoice_balance"] == "180.00"
    assert summary["collection_totals_by_currency"] == [
        {"currency": "MMK", "amount": "100.00"},
        {"currency": "USD", "amount": "50.00"},
    ]


@pytest.mark.asyncio
async def test_daily_close_returns_branch_scoped_summary(monkeypatch):
    business_id, branch_id = uuid4(), uuid4()
    session = AsyncMock()
    session.scalar.return_value = MagicMock(id=branch_id)
    summary = {
        "invoice_count": 1,
        "gross_sales": "100.00",
        "paid_on_invoices": "75.00",
        "invoice_balance": "25.00",
        "collections": [{"method": "cash", "currency": "MMK", "amount": "75.00"}],
        "collection_totals_by_currency": [{"currency": "MMK", "amount": "75.00"}],
    }
    get_summary = AsyncMock(return_value=summary)
    monkeypatch.setattr("app.api.daily_close.get_daily_sales_summary", get_summary)

    response = await daily_close(
        claims={"business_id": str(business_id), "branch_id": str(branch_id)},
        branch_id=branch_id,
        business_date=date(2026, 12, 2),
        timezone="Asia/Yangon",
        session=session,
        _auth={},
    )

    assert response.invoice_count == 1
    assert response.invoice_balance == "25.00"
    assert response.collection_totals_by_currency == [
        {"currency": "MMK", "amount": "75.00"}
    ]
    get_summary.assert_awaited_once()
