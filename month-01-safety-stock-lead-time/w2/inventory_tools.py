"""Three typed tools that an analyst, a script or a language model can call.

Run:  uv run python month-01-safety-stock-lead-time/w2/inventory_tools.py
      uv run python month-01-safety-stock-lead-time/w2/inventory_tools.py \\
          projected_cover '{"sku_id": "NF-CH-014", "dc": "BHX"}'

The first command lists the tools. The second calls one and prints its JSON answer.
"""

import json
import sys
from collections.abc import Callable
from math import ceil
from pathlib import Path
from typing import Literal, NamedTuple

import duckdb
import numpy as np
from classify import Item, classify
from cover import chance_of_lasting_until, first_arrival, remaining_waits
from history import demand, lead_times
from orders import OpenOrder, check_item, data_date, on_hand, open_orders, short_deliveries
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from safety_stock import buffer_from_distribution, buffer_from_promise

from shared.data.generate_northfield import POLICY_SERVICE_LEVEL
from shared.utils.loaders import connect

DATA = Path(__file__).parent / "data"


class Model(BaseModel):
    """Reject unknown fields, and do not let an answer change after it is built."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ItemQuery(Model):
    sku_id: str = Field(description="Product code, for example NF-CH-014")
    dc: str = Field(description="Distribution centre code, for example BHX")


class SafetyStockQuery(ItemQuery):
    service_level: float | None = Field(
        None,
        ge=0.5,
        lt=1,
        description="Chance one replenishment arrives before the shelf is empty, as a "
        "fraction such as 0.95. Leave out to use the target for the item's class.",
    )


class CoverQuery(ItemQuery):
    extra_days: float = Field(
        0,
        ge=0,
        allow_inf_nan=False,
        description="What if every open order takes this many days longer",
    )


class LeadTimeAnswer(Model):
    sku_id: str = Field(description="Product code")
    dc: str = Field(description="Distribution centre code")
    promised_days: float = Field(description="Days from order to delivery the supplier promises")
    mean_days: float = Field(description="Average days from order to delivery")
    std_days: float = Field(description="Standard deviation of days from order to delivery")
    p90_days: float = Field(description="9 in 10 past orders arrived within this many days")
    worst_days: float = Field(description="Longest past order, in days")
    receipts: int = Field(description="Number of past deliveries these figures come from")
    short_receipts: int = Field(description="Number of deliveries with units missing")
    received_share: float = Field(description="Fraction of ordered units that arrived, 0 to 1")


class SafetyStockAnswer(Model):
    sku_id: str = Field(description="Product code")
    dc: str = Field(description="Distribution centre code")
    item_class: str = Field(description="ABC letter (value) then XYZ letter (steadiness)")
    service_level: float = Field(description="Target used for reorder_point_units, as a fraction")
    todays_reorder_point_units: int = Field(
        description="Units: estimate of today's reorder point, from the last 12 months of demand "
        "and 95% service on the promised lead time. The system's stored value can differ"
    )
    todays_safety_stock_units: int = Field(description="Units of safety stock in that estimate")
    reorder_point_units: int = Field(
        description="Units: reorder point for service_level using every past lead time"
    )
    safety_stock_units: int = Field(description="Units of safety stock in reorder_point_units")


Status = Literal["ok", "at risk", "nothing on order", "no forecast"]


class OrderForecast(Model):
    po_id: str = Field(description="Purchase order number")
    units: int = Field(description="Units ordered")
    days_late: int = Field(description="Days past the promised date, 0 when not late")
    similar_deliveries: int = Field(
        description="Past deliveries that took longer than this order has waited so far"
    )
    expected_wait_days: float | None = Field(
        description="Expected days still to wait; null when no past delivery took this long"
    )


class CoverAnswer(Model):
    sku_id: str = Field(description="Product code")
    dc: str = Field(description="Distribution centre code")
    on_hand_units: int = Field(description="Units on the shelf at the latest weekly count")
    on_order_units: int = Field(description="Units ordered and not yet received")
    inventory_position_units: int = Field(description="Units on hand plus units on order")
    todays_reorder_point_units: int = Field(
        description="Units: estimate of today's reorder point, from the last 12 months of demand "
        "and 95% service on the promised lead time. The system's stored value can differ"
    )
    shelf_days: float = Field(description="Days the shelf lasts at average daily demand")
    orders: list[OrderForecast] = Field(description="Open orders, oldest first")
    first_arrival_days: float | None = Field(
        description="Expected days until the first open order lands; null when unknown"
    )
    chance_of_lasting: float | None = Field(
        description="Chance, 0 to 1, that the shelf lasts until then; null when unknown"
    )
    service_target: float = Field(description="Target chance for the item's class, 0 to 1")
    status: Status = Field(
        description="ok: chance_of_lasting meets service_target. at risk: it does not. "
        "nothing on order: no delivery to wait for, so compare the position with the reorder "
        "point. no forecast: every open order is older than any past delivery, so ask the "
        "supplier for a date"
    )


def lead_time(con: duckdb.DuckDBPyConnection, query: ItemQuery) -> LeadTimeAnswer:
    check_item(con, query.sku_id, query.dc)
    history = lead_times(con, query.sku_id, query.dc, data_date(con))
    short = short_deliveries(con, query.sku_id, query.dc)
    days = history.observed_days
    return LeadTimeAnswer(
        sku_id=query.sku_id,
        dc=query.dc,
        promised_days=history.promised_days,
        mean_days=days.mean(),
        std_days=days.std(ddof=1),
        p90_days=np.percentile(days, 90),
        worst_days=days.max(),
        receipts=short.receipts,
        short_receipts=short.short,
        received_share=short.received_share,
    )


def safety_stock(con: duckdb.DuckDBPyConnection, query: SafetyStockQuery) -> SafetyStockAnswer:
    item = _forecastable_item(con, query.sku_id, query.dc)
    d = demand(con, query.sku_id, query.dc)
    history = lead_times(con, query.sku_id, query.dc, data_date(con))
    level = item.service_target if query.service_level is None else query.service_level
    today = buffer_from_promise(*d, history.promised_days, POLICY_SERVICE_LEVEL)
    proposed = buffer_from_distribution(*d, history.observed_days, level)
    return SafetyStockAnswer(
        sku_id=query.sku_id,
        dc=query.dc,
        item_class=item.item_class,
        service_level=level,
        todays_reorder_point_units=ceil(today.reorder_point),
        todays_safety_stock_units=ceil(today.safety_stock),
        reorder_point_units=ceil(proposed.reorder_point),
        safety_stock_units=ceil(proposed.safety_stock),
    )


def projected_cover(con: duckdb.DuckDBPyConnection, query: CoverQuery) -> CoverAnswer:
    item = _forecastable_item(con, query.sku_id, query.dc)
    d = demand(con, query.sku_id, query.dc)
    history = lead_times(con, query.sku_id, query.dc, data_date(con))
    shelf = on_hand(con, query.sku_id, query.dc)
    orders = open_orders(con, query.sku_id, query.dc, data_date(con))

    waits = [
        remaining_waits(history.observed_days, o.days_waited) + query.extra_days for o in orders
    ]
    arrivals = first_arrival(waits)
    first_days = sum(days * p for days, p in arrivals) if arrivals else None
    chance = chance_of_lasting_until(arrivals, shelf, *d) if arrivals else None
    on_order = sum(o.qty for o in orders)
    today = buffer_from_promise(*d, history.promised_days, POLICY_SERVICE_LEVEL)

    return CoverAnswer(
        sku_id=query.sku_id,
        dc=query.dc,
        on_hand_units=shelf,
        on_order_units=on_order,
        inventory_position_units=shelf + on_order,
        todays_reorder_point_units=ceil(today.reorder_point),
        shelf_days=shelf / d.mean_daily,
        orders=[
            OrderForecast(
                po_id=o.po_id,
                units=o.qty,
                days_late=o.days_late,
                similar_deliveries=len(w),
                expected_wait_days=w.mean() if len(w) else None,
            )
            for o, w in zip(orders, waits, strict=True)
        ],
        first_arrival_days=first_days,
        chance_of_lasting=chance,
        service_target=item.service_target,
        status=_status(orders, chance, item.service_target),
    )


def _status(orders: list[OpenOrder], chance: float | None, target: float) -> Status:
    if not orders:
        return "nothing on order"
    if chance is None:
        return "no forecast"
    return "ok" if chance >= target else "at risk"


def _forecastable_item(con: duckdb.DuckDBPyConnection, sku_id: str, dc: str) -> Item:
    check_item(con, sku_id, dc)
    item = classify(con)[sku_id, dc]
    if item.category == "seasonal":
        raise ValueError(
            f"{sku_id} is a seasonal item, which needs a demand forecast. "
            "Use lead_time, or pick a non-seasonal item."
        )
    return item


class Tool(NamedTuple):
    name: str
    description: str
    input_model: type[ItemQuery]
    function: Callable[[duckdb.DuckDBPyConnection, ItemQuery], BaseModel]


TOOLS: dict[str, Tool] = {
    tool.name: tool
    for tool in [
        Tool(
            "lead_time",
            "How long this item's supplier really takes compared with the promise, and how "
            "often deliveries arrive short.",
            ItemQuery,
            lead_time,
        ),
        Tool(
            "safety_stock",
            "The item's class, an estimate of today's reorder point and safety stock, and what "
            "they should be for its service target. Not for seasonal items.",
            SafetyStockQuery,
            safety_stock,
        ),
        Tool(
            "projected_cover",
            "Whether the stock on the shelf will last until the next open order really lands, "
            "allowing for orders that are already late. Not for seasonal items.",
            CoverQuery,
            projected_cover,
        ),
    ]
}


def call(con: duckdb.DuckDBPyConnection, name: str, arguments: dict | str) -> BaseModel:
    """Check the arguments and run one tool. `arguments` is a dict or a JSON string."""
    if name not in TOOLS:
        raise ValueError(f"No tool called {name}. Choose one of: {', '.join(TOOLS)}.")
    tool = TOOLS[name]
    try:
        if isinstance(arguments, str):
            query = tool.input_model.model_validate_json(arguments)
        else:
            query = tool.input_model.model_validate(arguments)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'arguments'}: {e['msg']}" for e in error.errors()
        )
        raise ValueError(f"Bad arguments for {name}. {problems}") from None
    return tool.function(con, query)


def describe() -> list[dict]:
    """Name, description and JSON input schema of each tool, as LLM frameworks expect."""
    return [
        {
            "name": tool.name,
            "description": tool.description,
            "input_schema": tool.input_model.model_json_schema(),
        }
        for tool in TOOLS.values()
    ]


def main(argv: list[str]) -> None:
    if not argv:
        print(json.dumps(describe(), indent=2))
        return
    if len(argv) != 2:
        sys.exit("Give a tool name and its arguments in quotes, or nothing to list the tools.")
    try:
        answer = call(connect(DATA), *argv)
    except (ValueError, FileNotFoundError) as error:
        sys.exit(str(error))
    print(answer.model_dump_json(indent=2))


if __name__ == "__main__":
    main(sys.argv[1:])
