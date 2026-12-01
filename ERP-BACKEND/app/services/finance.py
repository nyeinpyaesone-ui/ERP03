"""Double-entry finance services; PostgreSQL is the authoritative ledger."""

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.models.finance import FinanceAccount, JournalEntry, JournalLine
from app.models.identity import Branch


def _money(value: Decimal) -> Decimal:
    if value < 0 or value.as_tuple().exponent < -2:
        raise ValidationError(
            "Amounts must be non-negative with at most two decimal places"
        )
    return value.quantize(Decimal("0.01"))


async def create_account(
    session: AsyncSession,
    *,
    business_id: UUID,
    code: str,
    name: str,
    account_type: str,
    allow_posting: bool = True,
) -> FinanceAccount:
    normalized_code = code.strip().upper()
    if not normalized_code or not name.strip():
        raise ValidationError("Account code and name are required")
    if account_type not in {"asset", "liability", "equity", "revenue", "expense"}:
        raise ValidationError("Unsupported account type")

    existing = await session.scalar(
        select(FinanceAccount.id).where(
            FinanceAccount.business_id == business_id,
            FinanceAccount.code == normalized_code,
        )
    )
    if existing is not None:
        raise ConflictError("Account code already exists in this business")

    account = FinanceAccount(
        business_id=business_id,
        code=normalized_code,
        name=name.strip(),
        account_type=account_type,
        allow_posting=allow_posting,
        active=True,
    )
    session.add(account)
    await session.commit()
    await session.refresh(account)
    return account


DEFAULT_CHART_OF_ACCOUNTS = (
    ("1000", "Cash on hand", "asset"),
    ("1010", "Payment clearing", "asset"),
    ("1100", "Accounts receivable", "asset"),
    ("1300", "Inventory", "asset"),
    ("2100", "Sales tax payable", "liability"),
    ("4000", "Sales revenue", "revenue"),
    ("5000", "Cost of goods sold", "expense"),
)


async def ensure_default_chart_of_accounts(
    session: AsyncSession, *, business_id: UUID
) -> None:
    """Seed a minimal, tenant-local chart for POS posting and first reports."""
    existing = set(
        (
            await session.scalars(
                select(FinanceAccount.code).where(
                    FinanceAccount.business_id == business_id
                )
            )
        ).all()
    )
    for code, name, account_type in DEFAULT_CHART_OF_ACCOUNTS:
        if code not in existing:
            session.add(
                FinanceAccount(
                    business_id=business_id,
                    code=code,
                    name=name,
                    account_type=account_type,
                    active=True,
                    allow_posting=True,
                )
            )
    await session.flush()


async def post_pos_sale_journal(
    session: AsyncSession,
    *,
    business_id: UUID,
    branch_id: UUID,
    invoice,
    payments: list,
    cost_of_goods_sold: Decimal,
) -> JournalEntry | None:
    """Post the POS sale and inventory cost in the caller's sale transaction."""
    required_codes = {"1000", "1010", "1100", "1300", "2100", "4000", "5000"}
    accounts = (
        await session.scalars(
            select(FinanceAccount).where(
                FinanceAccount.business_id == business_id,
                FinanceAccount.code.in_(required_codes),
                FinanceAccount.active.is_(True),
                FinanceAccount.allow_posting.is_(True),
            )
        )
    ).all()
    account_by_code = {account.code: account for account in accounts}
    if set(account_by_code) != required_codes:
        raise ValidationError(
            "POS posting requires the complete active default finance account set"
        )

    lines: list[tuple[str, str, Decimal, Decimal]] = []
    for payment in payments:
        cash_code = "1000" if payment.method.strip().lower() == "cash" else "1010"
        lines.append(
            (cash_code, f"POS collection: {payment.method}", payment.amount, Decimal("0"))
        )

    balance = invoice.total - invoice.paid
    if balance > 0:
        lines.append(("1100", "Customer receivable", balance, Decimal("0")))

    net_sales = invoice.subtotal - invoice.discount
    if net_sales > 0:
        lines.append(("4000", "POS sales revenue", Decimal("0"), net_sales))
    if invoice.tax > 0:
        lines.append(("2100", "Sales tax payable", Decimal("0"), invoice.tax))

    cost = cost_of_goods_sold.quantize(Decimal("0.01"))
    if cost > 0:
        lines.append(("5000", "Cost of goods sold", cost, Decimal("0")))
        lines.append(("1300", "Inventory relieved", Decimal("0"), cost))

    if not lines:
        return None

    debit_total = sum((line[2] for line in lines), Decimal("0"))
    credit_total = sum((line[3] for line in lines), Decimal("0"))
    if debit_total != credit_total:
        raise ValidationError("POS finance posting is not balanced")

    prefix = f"JE-{datetime.now(UTC):%Y%m}-"
    last = await session.scalar(
        select(func.max(JournalEntry.entry_no)).where(
            JournalEntry.business_id == business_id,
            JournalEntry.branch_id == branch_id,
            JournalEntry.entry_no.like(f"{prefix}%"),
        )
    )
    sequence = (
        int(last[len(prefix):]) + 1
        if last and last[len(prefix):].isdigit()
        else 1
    )
    fingerprint_payload = {
        "invoice_id": str(invoice.id),
        "currency": invoice.currency,
        "debit": str(debit_total),
        "credit": str(credit_total),
    }
    fingerprint = hashlib.sha256(
        json.dumps(fingerprint_payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    entry = JournalEntry(
        business_id=business_id,
        branch_id=branch_id,
        entry_no=f"{prefix}{sequence:06d}",
        currency=invoice.currency,
        description=f"POS sale {invoice.invoice_no}",
        source_type="pos_sale",
        source_id=invoice.id,
        idempotency_key=f"pos-sale:{invoice.id}",
        request_fingerprint=fingerprint,
        status="posted",
        posted_at=datetime.now(UTC),
    )
    session.add(entry)
    await session.flush()
    for line_no, (code, description, debit, credit) in enumerate(lines, start=1):
        session.add(
            JournalLine(
                entry_id=entry.id,
                account_id=account_by_code[code].id,
                line_no=line_no,
                description=description,
                debit=debit,
                credit=credit,
            )
        )
    await session.flush()
    return entry


async def list_accounts(
    session: AsyncSession, *, business_id: UUID
) -> list[FinanceAccount]:
    result = await session.scalars(
        select(FinanceAccount)
        .where(FinanceAccount.business_id == business_id)
        .order_by(FinanceAccount.code)
    )
    return list(result.all())


async def post_journal(
    session: AsyncSession,
    *,
    business_id: UUID,
    user_id: UUID | None,
    branch_id: UUID,
    currency: str,
    description: str,
    lines: list[dict],
    source_type: str | None = None,
    source_id: UUID | None = None,
    idempotency_key: str | None = None,
) -> JournalEntry:
    currency = currency.strip().upper()
    description = description.strip()
    if len(currency) != 3 or not currency.isalpha() or not description:
        raise ValidationError(
            "A valid ISO currency code and description are required"
        )
    if idempotency_key is not None and (
        not idempotency_key.strip() or len(idempotency_key) > 255
    ):
        raise ValidationError("Invalid idempotency key")

    normalized = []
    debit_total = Decimal("0")
    credit_total = Decimal("0")
    for item in lines:
        debit = _money(Decimal(item.get("debit", 0)))
        credit = _money(Decimal(item.get("credit", 0)))
        if (debit > 0) == (credit > 0):
            raise ValidationError(
                "Each journal line must contain exactly one positive side"
            )
        normalized.append(
            {
                "account_id": str(item["account_id"]),
                "description": item.get("description"),
                "debit": str(debit),
                "credit": str(credit),
            }
        )
        debit_total += debit
        credit_total += credit

    if len(normalized) < 2 or debit_total <= 0 or debit_total != credit_total:
        raise ValidationError(
            "Journal entry must contain at least two lines and balance exactly"
        )

    fingerprint_payload = {
        "branch_id": str(branch_id),
        "currency": currency,
        "description": description,
        "source_type": source_type,
        "source_id": str(source_id) if source_id else None,
        "lines": normalized,
    }
    fingerprint = hashlib.sha256(
        json.dumps(
            fingerprint_payload,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()

    async with session.begin():
        branch = await session.scalar(
            select(Branch)
            .where(
                Branch.id == branch_id,
                Branch.business_id == business_id,
                Branch.active.is_(True),
            )
            .with_for_update()
        )
        if branch is None:
            raise NotFoundError("Branch is unavailable in this business")

        if idempotency_key:
            existing = await session.scalar(
                select(JournalEntry)
                .where(
                    JournalEntry.business_id == business_id,
                    JournalEntry.branch_id == branch_id,
                    JournalEntry.idempotency_key == idempotency_key,
                )
                .with_for_update()
            )
            if existing is not None:
                if existing.request_fingerprint != fingerprint:
                    raise ConflictError(
                        "Idempotency key was already used for a different journal"
                    )
                return existing

        account_ids = {UUID(item["account_id"]) for item in normalized}
        accounts = (
            await session.scalars(
                select(FinanceAccount)
                .where(
                    FinanceAccount.id.in_(account_ids),
                    FinanceAccount.business_id == business_id,
                    FinanceAccount.active.is_(True),
                    FinanceAccount.allow_posting.is_(True),
                )
                .with_for_update()
            )
        ).all()
        account_map = {item.id: item for item in accounts}
        if set(account_map) != account_ids:
            raise NotFoundError(
                "One or more accounts are unavailable for posting in this business"
            )

        prefix = f"JE-{datetime.now(UTC):%Y%m}-"
        last = await session.scalar(
            select(func.max(JournalEntry.entry_no)).where(
                JournalEntry.business_id == business_id,
                JournalEntry.branch_id == branch_id,
                JournalEntry.entry_no.like(f"{prefix}%"),
            )
        )
        sequence = (
            int(last[len(prefix):]) + 1
            if last and last[len(prefix):].isdigit()
            else 1
        )
        entry = JournalEntry(
            business_id=business_id,
            branch_id=branch_id,
            entry_no=f"{prefix}{sequence:06d}",
            currency=currency,
            description=description,
            source_type=source_type,
            source_id=source_id,
            idempotency_key=idempotency_key,
            request_fingerprint=fingerprint,
            status="posted",
            created_by=user_id,
            posted_at=datetime.now(UTC),
        )
        session.add(entry)
        await session.flush()

        for index, item in enumerate(normalized, start=1):
            session.add(
                JournalLine(
                    entry_id=entry.id,
                    account_id=UUID(item["account_id"]),
                    line_no=index,
                    description=item["description"],
                    debit=Decimal(item["debit"]),
                    credit=Decimal(item["credit"]),
                )
            )
        await session.flush()
        return entry


async def get_journal(
    session: AsyncSession,
    *,
    business_id: UUID,
    branch_id: UUID,
    entry_id: UUID,
) -> tuple[JournalEntry, list[tuple[JournalLine, FinanceAccount]]]:
    entry = await session.scalar(
        select(JournalEntry).where(
            JournalEntry.id == entry_id,
            JournalEntry.business_id == business_id,
            JournalEntry.branch_id == branch_id,
        )
    )
    if entry is None:
        raise NotFoundError("Journal entry not found")

    rows = (
        await session.execute(
            select(JournalLine, FinanceAccount)
            .join(
                FinanceAccount,
                FinanceAccount.id == JournalLine.account_id,
            )
            .where(JournalLine.entry_id == entry.id)
            .order_by(JournalLine.line_no)
        )
    ).all()
    return entry, rows


async def trial_balance(
    session: AsyncSession,
    *,
    business_id: UUID,
    branch_id: UUID,
    currency: str,
) -> list[dict]:
    ledger_totals = (
        select(
            JournalLine.account_id.label("account_id"),
            func.sum(JournalLine.debit).label("debit"),
            func.sum(JournalLine.credit).label("credit"),
        )
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(
            JournalEntry.business_id == business_id,
            JournalEntry.branch_id == branch_id,
            JournalEntry.currency == currency.upper(),
            JournalEntry.status == "posted",
        )
        .group_by(JournalLine.account_id)
        .subquery()
    )
    rows = (
        await session.execute(
            select(
                FinanceAccount,
                func.coalesce(ledger_totals.c.debit, 0),
                func.coalesce(ledger_totals.c.credit, 0),
            )
            .outerjoin(
                ledger_totals,
                ledger_totals.c.account_id == FinanceAccount.id,
            )
            .where(
                FinanceAccount.business_id == business_id,
                FinanceAccount.active.is_(True),
            )
            .order_by(FinanceAccount.code)
        )
    ).all()

    result = []
    for account, debit, credit in rows:
        debit = Decimal(str(debit))
        credit = Decimal(str(credit))
        net = debit - credit
        result.append(
            {
                "account_id": account.id,
                "code": account.code,
                "name": account.name,
                "account_type": account.account_type,
                "debit": f"{debit:.2f}",
                "credit": f"{credit:.2f}",
                "net_debit": f"{max(net, Decimal('0')):.2f}",
                "net_credit": f"{max(-net, Decimal('0')):.2f}",
            }
        )
    return result
