"""Sort items into classes, and give each class its own service level.

ABC asks how much money moves through the item. XYZ asks how steady its demand is.
"""

from typing import NamedTuple

import duckdb

A_SHARE, B_SHARE = 0.80, 0.95  # A = items making up the first 80% of value, B = up to 95%
X_MAX, Y_MAX = 0.25, 0.40  # weekly std dev / weekly mean: X up to 0.25, Y up to 0.40, Z above

# Policy, not maths: these targets are Northfield's choice. Change them to suit your business.
SERVICE_TARGET = {
    "AX": 0.98, "AY": 0.97, "AZ": 0.95,
    "BX": 0.96, "BY": 0.95, "BZ": 0.92,
    "CX": 0.92, "CY": 0.90, "CZ": 0.88,
}  # fmt: skip


class Item(NamedTuple):
    sku_id: str
    location_id: str
    sku_name: str
    category: str
    unit_cost_usd: float
    yearly_value_usd: float  # all DCs together
    variation: float  # weekly std dev / weekly mean at this DC
    item_class: str  # for example "AX"

    @property
    def service_target(self) -> float:
        return SERVICE_TARGET[self.item_class]


def classify(con: duckdb.DuckDBPyConnection) -> dict[tuple[str, str], Item]:
    """Classify every item at every DC on the last 52 weeks of demand."""
    rows = con.execute(
        """
        WITH weekly AS (
            SELECT sku_id, location_id, units_shipped + units_shorted AS units
            FROM outbound_issues
            WHERE week_start > (SELECT max(week_start) - 7 * 52 FROM outbound_issues)
        ), by_value AS (
            SELECT sku_id, sum(units * unit_cost_usd) AS value
            FROM weekly JOIN sku_master USING (sku_id) GROUP BY sku_id
        ), abc AS (
            SELECT sku_id, value,
                   (sum(value) OVER (ORDER BY value DESC) - value) / sum(value) OVER ()
                       AS share_before
            FROM by_value
        ), xyz AS (
            SELECT sku_id, location_id, stddev_samp(units) / avg(units) AS variation
            FROM weekly GROUP BY ALL
        )
        SELECT sku_id, location_id, sku_name, category, unit_cost_usd, value, variation,
               CASE WHEN share_before < $a THEN 'A' WHEN share_before < $b THEN 'B' ELSE 'C' END
               || CASE WHEN variation <= $x THEN 'X' WHEN variation <= $y THEN 'Y' ELSE 'Z' END
        FROM xyz JOIN abc USING (sku_id) JOIN sku_master USING (sku_id)
        ORDER BY value DESC, location_id
        """,
        {"a": A_SHARE, "b": B_SHARE, "x": X_MAX, "y": Y_MAX},
    ).fetchall()
    return {(row[0], row[1]): Item(*row) for row in rows}
