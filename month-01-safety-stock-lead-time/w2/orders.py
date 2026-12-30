"""Read open orders, stock on hand and short deliveries for one SKU at one DC."""

from datetime import date, timedelta
from typing import NamedTuple

import duckdb


class OpenOrder(NamedTuple):
    po_id: str
    qty: int
    order_date: date
    promised_date: date
    days_waited: int  # since the order date
    days_late: int  # past the promised date, 0 when not late


class ShortDeliveries(NamedTuple):
    receipts: int
    short: int  # receipts with fewer units than were ordered
    received_share: float  # units received / units ordered


def data_date(con: duckdb.DuckDBPyConnection) -> date:
    """The day the data describes: the Sunday that closes the latest weekly stock count."""
    monday = con.execute("SELECT max(week_start) FROM inventory_snapshots").fetchone()[0]
    return monday + timedelta(days=6)


def check_item(con: duckdb.DuckDBPyConnection, sku_id: str, dc: str) -> None:
    """Refuse an item we hold no stock records for, and say what to try instead."""
    stocked_at = [
        row[0]
        for row in con.execute(
            """SELECT DISTINCT location_id FROM inventory_snapshots
               WHERE sku_id = $sku ORDER BY location_id""",
            {"sku": sku_id},
        ).fetchall()
    ]
    if dc in stocked_at:
        return
    advice = (
        f"It is stocked at {', '.join(stocked_at)}."
        if stocked_at
        else "Pick a sku_id from sku_master.csv, for example NF-CH-014."
    )
    raise ValueError(f"No item {sku_id} at {dc}. {advice}")


def open_orders(
    con: duckdb.DuckDBPyConnection, sku_id: str, dc: str, as_of: date
) -> list[OpenOrder]:
    """Orders not yet received, oldest first."""
    check_item(con, sku_id, dc)
    rows = con.execute(
        """
        SELECT po_id, qty_ordered, order_date, promised_date,
               $as_of - order_date,
               greatest($as_of - promised_date, 0)
        FROM orders_receipts
        WHERE sku_id = $sku AND dest = $dc AND receipt_date IS NULL
        ORDER BY order_date, po_id
        """,
        {"sku": sku_id, "dc": dc, "as_of": as_of},
    ).fetchall()
    return [OpenOrder(*row) for row in rows]


def on_hand(con: duckdb.DuckDBPyConnection, sku_id: str, dc: str) -> int:
    """Units on the shelf at the latest weekly count."""
    check_item(con, sku_id, dc)
    return con.execute(
        """SELECT arg_max(on_hand, week_start) FROM inventory_snapshots
           WHERE sku_id = $sku AND location_id = $dc""",
        {"sku": sku_id, "dc": dc},
    ).fetchone()[0]


def short_deliveries(con: duckdb.DuckDBPyConnection, sku_id: str, dc: str) -> ShortDeliveries:
    check_item(con, sku_id, dc)
    receipts, short, share = con.execute(
        """
        SELECT count(*),
               count(*) FILTER (qty_received < qty_ordered),
               sum(qty_received) / sum(qty_ordered)
        FROM orders_receipts
        WHERE sku_id = $sku AND dest = $dc AND receipt_date IS NOT NULL
        """,
        {"sku": sku_id, "dc": dc},
    ).fetchone()
    if not receipts:
        raise ValueError(f"{sku_id} at {dc} has no receipts yet. Pick an item with deliveries.")
    return ShortDeliveries(receipts, short, share)
