"""Cashier POS endpoints; checkout reuses the atomic sales domain service."""

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import Claims
from app.api.validation import validate_idempotency_key
from app.core.authorization import permission_dependency
from app.core.errors import ForbiddenError, NotFoundError
from app.db.session import get_db_session
from app.models.erp import (
    Invoice,
    InvoiceItem,
    Payment,
    Product,
    StockBalance,
    Warehouse,
)
from app.models.identity import Branch
from app.schemas.pos import (
    POSProductResponse,
    POSReceiptLine,
    POSReceiptPayment,
    POSReceiptResponse,
)
from app.schemas.sales import CreateSaleRequest, SaleResultResponse
from app.services.sales import SaleLine, SalePayment, create_pos_sale

router = APIRouter(prefix="/pos", tags=["pos"])


@router.get("/catalog", response_model=list[POSProductResponse])
async def cashier_catalog(
    branch_id: UUID,
    warehouse_id: UUID,
    claims: Claims,
    search: str | None = Query(default=None, max_length=120),
    barcode: str | None = Query(default=None, max_length=80),
    session: AsyncSession = Depends(get_db_session),
    _auth: dict = Depends(permission_dependency("sales.create")),
):
    business_id = UUID(claims["business_id"])
    if claims.get("branch_id") and str(branch_id) != str(claims["branch_id"]):
        raise ForbiddenError("Branch access denied")

    warehouse = await session.scalar(
        select(Warehouse)
        .join(Branch, Branch.id == Warehouse.branch_id)
        .where(
            Warehouse.id == warehouse_id,
            Warehouse.branch_id == branch_id,
            Branch.business_id == business_id,
            Warehouse.active.is_(True),
            Branch.active.is_(True),
        )
    )
    if warehouse is None:
        raise NotFoundError("Warehouse is unavailable in this business branch")

    statement = (
        select(Product, StockBalance.quantity)
        .outerjoin(
            StockBalance,
            (StockBalance.product_id == Product.id)
            & (StockBalance.warehouse_id == warehouse_id),
        )
        .where(
            Product.business_id == business_id,
            Product.branch_id == branch_id,
            Product.active.is_(True),
        )
    )
    if barcode:
        statement = statement.where(Product.barcode == barcode.strip())
    elif search:
        term = f"%{search.strip()}%"
        statement = statement.where(
            Product.name.ilike(term) | Product.sku.ilike(term)
        )

    rows = (
        await session.execute(statement.order_by(Product.name).limit(100))
    ).all()
    return [
        POSProductResponse(
            id=product.id,
            sku=product.sku,
            barcode=product.barcode,
            name=product.name,
            unit=product.unit,
            sale_price=str(product.sale_price),
            available_quantity=str(quantity or Decimal("0")),
        )
        for product, quantity in rows
    ]


@router.post("/checkout", response_model=SaleResultResponse, status_code=201)
async def checkout(
    payload: CreateSaleRequest,
    claims: Claims,
    session: AsyncSession = Depends(get_db_session),
    x_idempotency_key: str | None = Header(default=None),
    _auth: dict = Depends(permission_dependency("sales.create")),
):
    business_id = UUID(claims["business_id"])
    if claims.get("branch_id") and str(payload.branch_id) != str(claims["branch_id"]):
        raise ForbiddenError("Branch access denied")

    key = validate_idempotency_key(x_idempotency_key)
    result = await create_pos_sale(
        session,
        business_id=business_id,
        branch_id=payload.branch_id,
        warehouse_id=payload.warehouse_id,
        invoice_no=payload.invoice_no,
        customer_id=payload.customer_id,
        currency=payload.currency.upper(),
        lines=[SaleLine(**line.model_dump()) for line in payload.lines],
        payments=[
            SalePayment(**payment.model_dump()) for payment in payload.payments
        ],
        idempotency_key=f"{business_id}:{key}",
    )
    return SaleResultResponse(
        invoice_id=str(result.invoice_id),
        total=str(result.total),
        paid=str(result.paid),
        balance=str(result.balance),
    )


@router.get("/receipts/{invoice_id}", response_model=POSReceiptResponse)
async def receipt(
    invoice_id: UUID,
    branch_id: UUID,
    claims: Claims,
    session: AsyncSession = Depends(get_db_session),
    _auth: dict = Depends(permission_dependency("sales.create")),
):
    business_id = UUID(claims["business_id"])
    if claims.get("branch_id") and str(branch_id) != str(claims["branch_id"]):
        raise ForbiddenError("Branch access denied")

    invoice = await session.scalar(
        select(Invoice).where(
            Invoice.id == invoice_id,
            Invoice.business_id == business_id,
            Invoice.branch_id == branch_id,
        )
    )
    if invoice is None:
        raise NotFoundError("Receipt not found")

    line_rows = (
        await session.execute(
            select(InvoiceItem, Product)
            .join(Product, Product.id == InvoiceItem.product_id)
            .where(InvoiceItem.invoice_id == invoice.id)
            .order_by(InvoiceItem.id)
        )
    ).all()
    payments = (
        await session.scalars(
            select(Payment)
            .where(
                Payment.invoice_id == invoice.id,
                Payment.business_id == business_id,
                Payment.branch_id == branch_id,
            )
            .order_by(Payment.created_at)
        )
    ).all()

    return POSReceiptResponse(
        invoice_id=invoice.id,
        invoice_no=invoice.invoice_no,
        branch_id=invoice.branch_id,
        customer_id=invoice.customer_id,
        status=invoice.status,
        currency=invoice.currency,
        subtotal=str(invoice.subtotal),
        discount=str(invoice.discount),
        tax=str(invoice.tax),
        total=str(invoice.total),
        paid=str(invoice.paid),
        balance=str(invoice.total - invoice.paid),
        lines=[
            POSReceiptLine(
                product_id=item.product_id,
                sku=product.sku,
                name=product.name,
                quantity=str(item.quantity),
                unit_price=str(item.unit_price),
                discount=str(item.discount),
                tax=str(item.tax),
                line_total=str(item.line_total),
            )
            for item, product in line_rows
        ],
        payments=[
            POSReceiptPayment(
                method=payment.method,
                currency=payment.currency,
                amount=str(payment.amount),
                reference=payment.reference,
            )
            for payment in payments
        ],
    )
