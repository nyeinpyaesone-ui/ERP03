"""Read-only daily sales and payment collection summary."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.erp import Invoice, Payment


def business_day_bounds(business_date: date, timezone_name: str) -> tuple[datetime, datetime]:
    """Return a local business-day interval converted to UTC, DST-aware."""
    from zoneinfo import ZoneInfoNotFoundError

    try:
        zone = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Unknown IANA timezone") from exc

    start_local = datetime.combine(business_date, datetime.min.time(), tzinfo=zone)
    end_local = datetime.combine(
        date.fromordinal(business_date.toordinal() + 1),
        datetime.min.time(),
        tzinfo=zone,
    )
    return start_local.astimezone(ZoneInfo("UTC")), end_local.astimezone(ZoneInfo("UTC"))


async def get_daily_sales_summary(
    session: AsyncSession,
    *,
    business_id: UUID,
    branch_id: UUID,
    start_utc: datetime,
    end_utc: datetime,
) -> dict:
    """Summarize invoices created and payments received in the requested interval."""
    invoice_result = await session.execute(
        select(
            func.count(Invoice.id),
            func.coalesce(func.sum(Invoice.total), 0),
            func.coalesce(func.sum(Invoice.paid), 0),
        ).where(
            Invoice.business_id == business_id,
            Invoice.branch_id == branch_id,
            Invoice.created_at >= start_utc,
            Invoice.created_at < end_utc,
        )
    )
    invoice_count, gross_sales, paid_on_invoices = invoice_result.one()

    payment_result = await session.execute(
        select(
            Payment.method,
            func.coalesce(func.sum(Payment.amount), 0),
            Payment.currency,
        )
        .where(
            Payment.business_id == business_id,
            Payment.branch_id == branch_id,
            Payment.created_at >= start_utc,
            Payment.created_at < end_utc,
        )
        .group_by(Payment.method, Payment.currency)
        .order_by(Payment.currency, Payment.method)
    )
    collections = [
        {"method": method, "currency": currency, "amount": str(amount)}
        for method, amount, currency in payment_result.all()
    ]

    return {
        "invoice_count": int(invoice_count),
        "gross_sales": str(gross_sales),
        "paid_on_invoices": str(paid_on_invoices),
        "invoice_balance": str(Decimal(str(gross_sales)) - Decimal(str(paid_on_invoices))),
        "collections": collections,
        "collection_total": str(sum((Decimal(item["amount"]) for item in collections), Decimal("0"))),
    }
