"""Row schemas for the Northfield Pantry tables. All data is fictional."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Row(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Sku(Row):
    sku_id: str
    sku_name: str
    category: Literal["ambient grocery", "chilled", "seasonal"]
    storage_type: Literal["ambient", "chilled", "frozen"]
    shelf_life_days: int = Field(gt=0)
    unit_cost_usd: float = Field(gt=0)
    weight_kg: float = Field(gt=0)
    cube_m3: float = Field(gt=0)
    abc_class: Literal["A", "B", "C"]


class Location(Row):
    location_id: str
    name: str
    type: Literal["plant", "DC", "port", "customer zone"]
    region: Literal["EMEA", "AMER", "APAC"]
    country: str = Field(min_length=2, max_length=2)


class OrderReceipt(Row):
    po_id: str
    supplier_id: str
    origin_country: str = Field(min_length=2, max_length=2)
    sku_id: str
    dest: str
    order_date: date
    promised_date: date
    receipt_date: date | None  # None while the order is still open
    qty_ordered: int = Field(gt=0)
    qty_received: int = Field(ge=0)

    @model_validator(mode="after")
    def dates_and_quantities_agree(self):
        if self.promised_date <= self.order_date:
            raise ValueError("promised_date must be after order_date")
        if self.receipt_date is None and self.qty_received:
            raise ValueError("an open order cannot have a received quantity")
        if self.receipt_date is not None and self.receipt_date <= self.order_date:
            raise ValueError("receipt_date must be after order_date")
        return self


class OutboundIssue(Row):
    sku_id: str
    location_id: str
    week_start: date
    units_shipped: int = Field(ge=0)
    units_shorted: int = Field(ge=0)


class InventorySnapshot(Row):
    """Position at the close of the week. Lot fields describe the oldest lot on hand."""

    sku_id: str
    location_id: str
    week_start: date
    on_hand: int = Field(ge=0)
    on_order: int = Field(ge=0)
    allocated: int = Field(ge=0)
    in_transit: int = Field(ge=0)
    lot_id: str | None
    expiry_date: date | None


TABLES: dict[str, type[Row]] = {
    "sku_master": Sku,
    "locations": Location,
    "orders_receipts": OrderReceipt,
    "outbound_issues": OutboundIssue,
    "inventory_snapshots": InventorySnapshot,
}
