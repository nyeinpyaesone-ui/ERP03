"""Tenant-scoped chart of accounts, journal and trial-balance API."""

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import Claims
from app.core.authorization import permission_dependency
from app.core.errors import ForbiddenError, NotFoundError
from app.db.session import get_db_session
from app.models.identity import Branch
from app.schemas.finance import (
    AccountCreate,
    AccountResponse,
    JournalCreate,
    JournalLineResponse,
    JournalResponse,
    TrialBalanceResponse,
    TrialBalanceRow,
)
from app.services import finance

router = APIRouter(prefix="/finance", tags=["finance"])


@router.post("/accounts", response_model=AccountResponse, status_code=201)
async def add_account(
    payload: AccountCreate,
    claims: Claims,
    session: AsyncSession = Depends(get_db_session),
    _auth: dict = Depends(permission_dependency("finance.accounts.manage")),
):
    account = await finance.create_account(
        session,
        business_id=UUID(claims["business_id"]),
        **payload.model_dump(),
    )
    return AccountResponse.model_validate(account)


@router.get("/accounts", response_model=list[AccountResponse])
async def get_accounts(
    claims: Claims,
    session: AsyncSession = Depends(get_db_session),
    _auth: dict = Depends(permission_dependency("finance.accounts.view")),
):
    items = await finance.list_accounts(
        session,
        business_id=UUID(claims["business_id"]),
    )
    return [AccountResponse.model_validate(item) for item in items]


def _journal_response(entry, rows) -> JournalResponse:
    return JournalResponse(
        id=entry.id,
        entry_no=entry.entry_no,
        branch_id=entry.branch_id,
        currency=entry.currency,
        description=entry.description,
        status=entry.status,
        posted_at=entry.posted_at,
        lines=[
            JournalLineResponse(
                account_id=account.id,
                account_code=account.code,
                account_name=account.name,
                description=line.description,
                debit=str(line.debit),
                credit=str(line.credit),
            )
            for line, account in rows
        ],
    )


@router.post("/journals", response_model=JournalResponse, status_code=201)
async def create_journal(
    payload: JournalCreate,
    claims: Claims,
    session: AsyncSession = Depends(get_db_session),
    x_idempotency_key: str | None = Header(default=None),
    _auth: dict = Depends(permission_dependency("finance.journals.post")),
):
    claim_branch = claims.get("branch_id")
    if claim_branch and str(payload.branch_id) != str(claim_branch):
        raise ForbiddenError("Branch access denied")

    entry = await finance.post_journal(
        session,
        business_id=UUID(claims["business_id"]),
        user_id=UUID(claims["sub"]) if claims.get("sub") else None,
        branch_id=payload.branch_id,
        currency=payload.currency,
        description=payload.description,
        lines=[line.model_dump(mode="json") for line in payload.lines],
        source_type=payload.source_type,
        source_id=payload.source_id,
        idempotency_key=x_idempotency_key,
    )
    entry, rows = await finance.get_journal(
        session,
        business_id=UUID(claims["business_id"]),
        branch_id=payload.branch_id,
        entry_id=entry.id,
    )
    return _journal_response(entry, rows)


@router.get("/journals/{entry_id}", response_model=JournalResponse)
async def read_journal(
    entry_id: UUID,
    branch_id: UUID,
    claims: Claims,
    session: AsyncSession = Depends(get_db_session),
    _auth: dict = Depends(permission_dependency("finance.journals.view")),
):
    if claims.get("branch_id") and str(branch_id) != str(claims["branch_id"]):
        raise ForbiddenError("Branch access denied")
    entry, rows = await finance.get_journal(
        session,
        business_id=UUID(claims["business_id"]),
        branch_id=branch_id,
        entry_id=entry_id,
    )
    return _journal_response(entry, rows)


@router.get("/trial-balance", response_model=TrialBalanceResponse)
async def read_trial_balance(
    branch_id: UUID,
    claims: Claims,
    currency: str = Query(default="MMK", min_length=3, max_length=3),
    session: AsyncSession = Depends(get_db_session),
    _auth: dict = Depends(permission_dependency("finance.reports.view")),
):
    if claims.get("branch_id") and str(branch_id) != str(claims["branch_id"]):
        raise ForbiddenError("Branch access denied")
    branch = await session.get(Branch, branch_id)
    if (
        branch is None
        or branch.business_id != UUID(claims["business_id"])
        or not branch.active
    ):
        raise NotFoundError("Branch is unavailable in this business")

    rows = await finance.trial_balance(
        session,
        business_id=UUID(claims["business_id"]),
        branch_id=branch_id,
        currency=currency,
    )
    total_debit = sum(
        (Decimal(row["debit"]) for row in rows),
        Decimal("0"),
    )
    total_credit = sum(
        (Decimal(row["credit"]) for row in rows),
        Decimal("0"),
    )
    return TrialBalanceResponse(
        branch_id=branch_id,
        currency=currency.upper(),
        rows=[TrialBalanceRow(**row) for row in rows],
        total_debit=f"{total_debit:.2f}",
        total_credit=f"{total_credit:.2f}",
    )
