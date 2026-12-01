"""Integration coverage for the double-entry finance ledger."""

from decimal import Decimal
from uuid import uuid4

import pytest

from app.core.errors import NotFoundError, ValidationError
from app.db.session import SessionFactory
from app.services.bootstrap import bootstrap_business
from app.services.finance import create_account, post_journal, trial_balance

pytestmark = pytest.mark.integration


async def _business(prefix: str):
    async with SessionFactory() as session, session.begin():
        return await bootstrap_business(
            session,
            business_name=f"{prefix} Business",
            business_code=f"{prefix}-{uuid4().hex[:8]}",
            branch_name="Main",
            branch_code="MAIN",
            owner_email=f"{uuid4().hex}@example.com",
            owner_password="Correct-Horse-123",
            owner_name="Owner",
        )


@pytest.mark.asyncio
async def test_balanced_journal_posts_once_and_trial_balance_balances():
    business, branch, _warehouse, user = await _business("FIN")
    async with SessionFactory() as session:
        cash = await create_account(
            session,
            business_id=business.id,
            code="9001",
            name="Cash",
            account_type="asset",
        )
    async with SessionFactory() as session:
        sales = await create_account(
            session,
            business_id=business.id,
            code="9002",
            name="Sales revenue",
            account_type="revenue",
        )

    key = f"journal-{uuid4().hex}"
    command = [
        {
            "account_id": str(cash.id),
            "debit": "125.00",
            "credit": "0",
            "description": "Cash received",
        },
        {
            "account_id": str(sales.id),
            "debit": "0",
            "credit": "125.00",
            "description": "Sale",
        },
    ]
    async with SessionFactory() as session:
        first = await post_journal(
            session,
            business_id=business.id,
            user_id=user.id,
            branch_id=branch.id,
            currency="MMK",
            description="POS daily sales",
            lines=command,
            source_type="pos_batch",
            idempotency_key=key,
        )
    async with SessionFactory() as session:
        replay = await post_journal(
            session,
            business_id=business.id,
            user_id=user.id,
            branch_id=branch.id,
            currency="MMK",
            description="POS daily sales",
            lines=command,
            source_type="pos_batch",
            idempotency_key=key,
        )
    assert replay.id == first.id

    async with SessionFactory() as session:
        rows = await trial_balance(
            session,
            business_id=business.id,
            branch_id=branch.id,
            currency="MMK",
        )
    assert sum(Decimal(row["debit"]) for row in rows) == Decimal("125.00")
    assert sum(Decimal(row["credit"]) for row in rows) == Decimal("125.00")


@pytest.mark.asyncio
async def test_journal_rejects_unbalanced_amounts_without_writing():
    business, branch, _warehouse, user = await _business("FINBAD")
    async with SessionFactory() as session:
        cash = await create_account(
            session,
            business_id=business.id,
            code="9001",
            name="Cash",
            account_type="asset",
        )
    async with SessionFactory() as session:
        sales = await create_account(
            session,
            business_id=business.id,
            code="9002",
            name="Sales",
            account_type="revenue",
        )

    async with SessionFactory() as session:
        with pytest.raises(ValidationError, match="balance exactly"):
            await post_journal(
                session,
                business_id=business.id,
                user_id=user.id,
                branch_id=branch.id,
                currency="MMK",
                description="Unbalanced",
                lines=[
                    {
                        "account_id": str(cash.id),
                        "debit": "10.00",
                        "credit": "0",
                    },
                    {
                        "account_id": str(sales.id),
                        "debit": "0",
                        "credit": "9.00",
                    },
                ],
            )


@pytest.mark.asyncio
async def test_journal_cannot_post_another_business_account():
    business_a, branch_a, _warehouse_a, user_a = await _business("FINA")
    business_b, _branch_b, _warehouse_b, _user_b = await _business("FINB")
    async with SessionFactory() as session:
        foreign = await create_account(
            session,
            business_id=business_b.id,
            code="9001",
            name="Foreign cash",
            account_type="asset",
        )

    async with SessionFactory() as session:
        with pytest.raises(NotFoundError):
            await post_journal(
                session,
                business_id=business_a.id,
                user_id=user_a.id,
                branch_id=branch_a.id,
                currency="MMK",
                description="Cross tenant",
                lines=[
                    {
                        "account_id": str(foreign.id),
                        "debit": "5.00",
                        "credit": "0",
                    },
                    {
                        "account_id": str(foreign.id),
                        "debit": "0",
                        "credit": "5.00",
                    },
                ],
            )
