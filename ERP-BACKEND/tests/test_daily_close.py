"""Daily close report scope and business-timezone regression tests."""

from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from app.api.daily_close import daily_close
from app.core.errors import ForbiddenError, NotFoundError, ValidationError
from app.services.daily_close import business_day_bounds


def test_business_day_bounds_respect_asia_yangon_offset():
    start, end = business_day_bounds(date(2026, 12, 2), "Asia/Yangon")
    assert start == datetime(2026, 12, 1, 17, 30, tzinfo=timezone.utc)
    assert end - start == timedelta(days=1)


def test_business_day_bounds_handle_dst_transition():
    start, end = business_day_bounds(date(2026, 3, 8), "America/New_York")
    assert start.tzinfo == timezone.utc
    assert end.tzinfo == timezone.utc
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
