from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from app.core.errors import InsufficientStockError, ValidationError
from app.models.erp import StockBalance
from app.services.inventory import adjust_stock, transfer_stock


@pytest.mark.asyncio
async def test_adjust_stock_rejects_deduction_without_balance():
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session = AsyncMock()
    session.execute.return_value = result

    with pytest.raises(InsufficientStockError):
        await adjust_stock(
            session,
            warehouse_id=uuid4(),
            product_id=uuid4(),
            quantity_delta=Decimal("-1"),
            movement_type="sale",
        )

    session.flush.assert_not_awaited()


def _balance(warehouse_id, product_id, quantity):
    return StockBalance(
        warehouse_id=warehouse_id,
        product_id=product_id,
        quantity=Decimal(quantity),
        updated_at=datetime.now(UTC),
    )


def _scalar_result(value):
    result = MagicMock()
    result.scalar_one_or_none.return_value = value
    return result


@pytest.mark.asyncio
async def test_transfer_stock_moves_quantity_and_records_balanced_ledger_pair():
    low_id, high_id = sorted((uuid4(), uuid4()), key=str)
    product_id = uuid4()
    destination = _balance(low_id, product_id, "2")
    source = _balance(high_id, product_id, "8")
    session = MagicMock()
    session.execute = AsyncMock(
        side_effect=[_scalar_result(destination), _scalar_result(source)]
    )
    session.add_all = MagicMock()

    returned_source, returned_destination = await transfer_stock(
        session,
        source_warehouse_id=high_id,
        destination_warehouse_id=low_id,
        product_id=product_id,
        quantity=Decimal("3"),
        unit_cost=Decimal("12.50"),
    )

    assert returned_source.quantity == Decimal("5")
    assert returned_destination.quantity == Decimal("5")
    session.execute.assert_awaited()
    movements = session.add_all.call_args.args[0]
    assert len(movements) == 2
    assert [item.movement_type for item in movements] == [
        "transfer_out",
        "transfer_in",
    ]
    assert [item.quantity_delta for item in movements] == [
        Decimal("-3"),
        Decimal("3"),
    ]
    assert all(item.unit_cost == Decimal("12.50") for item in movements)


@pytest.mark.asyncio
async def test_transfer_stock_rejects_insufficient_source_balance():
    low_id, high_id = sorted((uuid4(), uuid4()), key=str)
    product_id = uuid4()
    source = _balance(high_id, product_id, "1")
    session = MagicMock()
    session.execute = AsyncMock(
        side_effect=[_scalar_result(None), _scalar_result(source)]
    )
    session.add = MagicMock()

    with pytest.raises(InsufficientStockError):
        await transfer_stock(
            session,
            source_warehouse_id=high_id,
            destination_warehouse_id=low_id,
            product_id=product_id,
            quantity=Decimal("2"),
        )

    session.add.assert_not_called()


@pytest.mark.asyncio
async def test_transfer_stock_initializes_missing_destination_balance():
    low_id, high_id = sorted((uuid4(), uuid4()), key=str)
    product_id = uuid4()
    source = _balance(high_id, product_id, "4")
    session = MagicMock()
    session.execute = AsyncMock(
        side_effect=[_scalar_result(None), _scalar_result(source)]
    )
    session.add = MagicMock()
    session.add_all = MagicMock()
    session.flush = AsyncMock()

    returned_source, returned_destination = await transfer_stock(
        session,
        source_warehouse_id=high_id,
        destination_warehouse_id=low_id,
        product_id=product_id,
        quantity=Decimal("1.5"),
    )

    assert returned_source.quantity == Decimal("2.5")
    assert returned_destination.quantity == Decimal("1.5")
    session.add.assert_called_once_with(returned_destination)
    session.flush.assert_awaited_once()
    assert len(session.add_all.call_args.args[0]) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("source_id", "destination_id", "quantity"),
    [
        (uuid4(), uuid4(), Decimal("0")),
        (uuid4(), uuid4(), Decimal("-1")),
        (uuid4(), uuid4(), Decimal("1")),
    ],
)
async def test_transfer_stock_rejects_invalid_transfer_arguments(
    source_id, destination_id, quantity
):
    if quantity == Decimal("1"):
        destination_id = source_id
    session = MagicMock()
    session.execute = AsyncMock()

    with pytest.raises(ValidationError):
        await transfer_stock(
            session,
            source_warehouse_id=source_id,
            destination_warehouse_id=destination_id,
            product_id=uuid4(),
            quantity=quantity,
        )

    session.execute.assert_not_awaited()
