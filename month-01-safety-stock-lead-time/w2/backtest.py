"""Would the remaining-wait estimate have been right, on each Sunday of the past year?

On each Sunday we look only at what was known that night, estimate how much longer each late
order will take, and then compare with the day it really arrived.
"""

from datetime import date
from typing import NamedTuple

import duckdb
from cover import remaining_waits
from history import MIN_RECEIPTS


class Case(NamedTuple):
    sunday: date
    po_id: str
    estimated_days: float | None  # None when no past delivery had taken this long
    actual_days: int


def backtest(con: duckdb.DuckDBPyConnection, sundays: list[date]) -> list[Case]:
    """One case per Sunday and late, non-seasonal order.

    Only receipts dated on or before that Sunday feed the estimate. Items with fewer than
    MIN_RECEIPTS of them by then are skipped. Orders that have still not arrived are left out,
    because there is no real wait to compare with.
    """
    rows = con.execute(
        """
        WITH late AS (
            SELECT sunday, po_id, sku_id, dest,
                   sunday - order_date AS waited, receipt_date - sunday AS actual
            FROM (SELECT unnest($sundays::DATE[]) AS sunday)
            JOIN orders_receipts ON promised_date < sunday AND receipt_date > sunday
            JOIN sku_master USING (sku_id)
            WHERE category <> 'seasonal'
        )
        SELECT late.sunday, late.po_id, waited, actual, list(past.receipt_date - past.order_date)
        FROM late
        JOIN orders_receipts AS past
          ON past.sku_id = late.sku_id AND past.dest = late.dest AND past.receipt_date <= sunday
        GROUP BY late.sunday, late.po_id, waited, actual
        HAVING count(*) >= $minimum
        ORDER BY late.sunday, late.po_id
        """,
        {"sundays": sundays, "minimum": MIN_RECEIPTS},
    ).fetchall()
    cases = []
    for sunday, po_id, waited, actual, observed in rows:
        waits = remaining_waits(observed, waited)
        estimate = float(waits.mean()) if len(waits) else None
        cases.append(Case(sunday, po_id, estimate, actual))
    return cases
