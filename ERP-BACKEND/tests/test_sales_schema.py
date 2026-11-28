"""Validation tests for POS decimal precision contracts."""

from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.schemas.sales import SaleLineRequest, SalePaymentRequest
from pydantic import ValidationError


PRODUCT_ID = UUID("11111111-1111-1111-1111-111111111111")


def test_sale_line_accepts_database_supported_precision():
    line = SaleLineRequest(
        product_id=PRODUCT_ID,
        quantity="1.125",
        unit_price="1250.50",
        discount="10.25",
        tax="2.00",
    )

    assert line.quantity == Decimal("1.125")
    assert line.unit_price == Decimal("1250.50")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("unit_price", "1.001"),
        ("discount", "0.001"),
        ("tax", "0.001"),
    ],
)
def test_sale_line_rejects_money_precision_beyond_database_scale(field, value):
    with pytest.raises(ValidationError):
        SaleLineRequest(product_id=PRODUCT_ID, quantity="1", **{field: value})


def test_sale_line_rejects_quantity_precision_beyond_database_scale():
    with pytest.raises(ValidationError):
        SaleLineRequest(product_id=PRODUCT_ID, quantity="1.0001")


def test_payment_rejects_precision_beyond_database_scale():
    with pytest.raises(ValidationError):
        SalePaymentRequest(method="cash", amount="10.001")


def test_payment_accepts_two_decimal_places():
    payment = SalePaymentRequest(method="cash", amount="10.25")
    assert payment.amount == Decimal("10.25")
