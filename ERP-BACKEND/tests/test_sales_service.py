from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.core.errors import PaymentError
from app.services.sales import SaleLine, SalePayment, create_pos_sale


@pytest.mark.asyncio
async def test_pos_sale_rejects_overpayment_before_transaction():
    session = AsyncMock()
    with pytest.raises(PaymentError, match="Overpayment"):
        await create_pos_sale(
            session,
            business_id=uuid4(),
            branch_id=uuid4(),
            warehouse_id=uuid4(),
            invoice_no="INV-0001",
            lines=[SaleLine(product_id=uuid4(), quantity=Decimal("1"), unit_price=Decimal("100"))],
            payments=[SalePayment(method="cash", amount=Decimal("101"))],
        )
    session.begin.assert_not_called()



@pytest.mark.parametrize(
    ("unit_price", "quantity", "expected_subtotal"),
    [
        ("10.00", "1.000", "10.00"),
        ("10.00", "1.005", "10.05"),
        ("1.00", "1.005", "1.01"),
        ("1.00", "1.015", "1.02"),
    ],
)
def test_pos_line_subtotal_uses_half_up_currency_rounding(
    unit_price, quantity, expected_subtotal
):
    from app.services.sales import calculate_line_amounts

    subtotal, total = calculate_line_amounts(
        Decimal(unit_price), Decimal(quantity), Decimal("0.00"), Decimal("0.00")
    )

    assert subtotal == Decimal(expected_subtotal)
    assert total == Decimal(expected_subtotal)


def test_pos_line_total_applies_discount_and_tax_after_subtotal_rounding():
    from app.services.sales import calculate_line_amounts

    subtotal, total = calculate_line_amounts(
        Decimal("10.00"), Decimal("1.005"), Decimal("0.05"), Decimal("0.02")
    )

    assert subtotal == Decimal("10.05")
    assert total == Decimal("10.02")


@pytest.mark.asyncio
async def test_pos_sale_preflight_uses_rounded_line_total_for_overpayment():
    session = AsyncMock()

    # 1.00 × 1.005 rounds to 1.01; paying exactly 1.01 is not an overpayment.
    with pytest.raises(Exception) as exc:
        await create_pos_sale(
            session,
            business_id=uuid4(),
            branch_id=uuid4(),
            warehouse_id=uuid4(),
            invoice_no="INV-ROUND-1",
            lines=[
                SaleLine(
                    product_id=uuid4(),
                    quantity=Decimal("1.005"),
                    unit_price=Decimal("1.00"),
                )
            ],
            payments=[SalePayment(method="cash", amount=Decimal("1.01"))],
        )
    # The preflight passes; the mocked session fails later because no DB result exists.
    assert "Overpayment" not in str(exc.value)
    session.begin.assert_not_called()
