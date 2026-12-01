"""Inventory operation request and response contracts."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field


class TransferStockRequest(BaseModel):
    branch_id: UUID
    source_warehouse_id: UUID
    destination_warehouse_id: UUID
    product_id: UUID
    quantity: Decimal = Field(gt=0)
    unit_cost: Decimal = Field(default=Decimal("0"), ge=0)


class TransferStockResponse(BaseModel):
    product_id: UUID
    source_warehouse_id: UUID
    destination_warehouse_id: UUID
    transferred_quantity: str
    source_quantity: str
    destination_quantity: str
