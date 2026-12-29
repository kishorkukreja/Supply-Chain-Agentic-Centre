"""Read demand and lead-time history for one SKU at one DC."""

from datetime import date
from typing import NamedTuple

import duckdb
import numpy as np

MIN_RECEIPTS = 10


class LeadTimes(NamedTuple):
    promised_days: float  # median of promised_date - order_date
    observed_days: np.ndarray  # receipt_date - order_date, one entry per received order
    open_overdue: int  # orders past their promise and still not received


class Demand(NamedTuple):
    mean_daily: float
    std_daily: float


def lead_times(con: duckdb.DuckDBPyConnection, sku_id: str, dest: str, as_of: date) -> LeadTimes:
    promised, observed, open_overdue = con.execute(
        """
        SELECT
            median(promised_date - order_date),
            list(receipt_date - order_date ORDER BY po_id) FILTER (receipt_date IS NOT NULL),
            count(*) FILTER (receipt_date IS NULL AND promised_date < $as_of)
        FROM orders_receipts
        WHERE sku_id = $sku AND dest = $dest
        """,
        {"sku": sku_id, "dest": dest, "as_of": as_of},
    ).fetchall()[0]
    received = len(observed or [])
    if received < MIN_RECEIPTS:
        raise ValueError(
            f"{sku_id} at {dest} has {received} receipts; {MIN_RECEIPTS} are needed "
            "to describe a lead-time distribution"
        )
    return LeadTimes(promised, np.array(observed, dtype=float), open_overdue)


def demand(
    con: duckdb.DuckDBPyConnection, sku_id: str, location_id: str, weeks: int = 52
) -> Demand:
    """Daily demand over the last `weeks` weeks, assuming each day is independent of the next.

    Shorted units count as demand. Shipments alone understate it whenever stock ran out.
    """
    mean_weekly, std_weekly, found = con.execute(
        """
        SELECT
            avg(units_shipped + units_shorted),
            stddev_samp(units_shipped + units_shorted),
            count(*)
        FROM outbound_issues
        WHERE sku_id = $sku AND location_id = $loc
          AND week_start > (SELECT max(week_start) - 7 * $weeks::INT FROM outbound_issues)
        """,
        {"sku": sku_id, "loc": location_id, "weeks": weeks},
    ).fetchall()[0]
    if found < weeks:
        raise ValueError(f"{sku_id} at {location_id} has {found} weeks of demand, not {weeks}")
    return Demand(mean_weekly / 7, std_weekly / 7**0.5)
