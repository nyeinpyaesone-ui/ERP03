"""POS cashier-facing catalog and receipt contracts."""
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel


class POSProductResponse(BaseModel):
    id: UUID
    sku: str
    barcode: str | None
    name: str
    unit: str
    sale_price: str
    available_quantity: str


class POSReceiptLine(BaseModel):
    product_id: UUID
    sku: str
    name: str
    quantity: str
    unit_price: str
    discount: str
    tax: str
    line_total: str


class POSReceiptPayment(BaseModel):
    method: str
    currency: str
    amount: str
    reference: str | None


class POSReceiptResponse(BaseModel):
    invoice_id: UUID
    invoice_no: str
    branch_id: UUID
    customer_id: UUID | None
    status: str
    currency: str
    subtotal: str
    discount: str
    tax: str
    total: str
    paid: str
    balance: str
    lines: list[POSReceiptLine]
    payments: list[POSReceiptPayment]
