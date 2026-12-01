"""Daily sales reconciliation response contract."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class DailyCloseResponse(BaseModel):
    business_date: date
    timezone: str = Field(min_length=1, max_length=64)
    currency_scope: Literal["mixed", "per_collection_currency"] = "per_collection_currency"
    invoice_count: int
    gross_sales: str
    paid_on_invoices: str
    invoice_balance: str
    collections: list[dict[str, str]]
    collection_total: str
