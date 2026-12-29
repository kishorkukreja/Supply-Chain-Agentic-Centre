"""Compare the buffer Northfield plans with the buffer its receipts call for.

Run:  uv run python month-01-safety-stock-lead-time/w1/report.py
"""

from math import ceil

import numpy as np
from history import demand, lead_times
from safety_stock import (
    buffer_from_distribution,
    buffer_from_mean_and_std,
    buffer_from_promise,
    service_from_reorder_point,
)

from shared.data.generate_northfield import AS_OF, POLICY_SERVICE_LEVEL
from shared.utils.loaders import connect

EXAMPLES = [("NF-AM-012", "RTM"), ("NF-CH-005", "RTM"), ("NF-CH-014", "RTM")]


def main() -> None:
    con = connect()
    target = POLICY_SERVICE_LEVEL
    print(f"Target cycle service level {target:.0%}, history to {AS_OF}\n")

    for sku_id, dc in EXAMPLES:
        name = con.execute("SELECT sku_name FROM sku_master WHERE sku_id = ?", [sku_id]).fetchone()[
            0
        ]
        d = demand(con, sku_id, dc)
        lt = lead_times(con, sku_id, dc, AS_OF)
        p50, p90 = np.percentile(lt.observed_days, [50, 90])
        print(f"{sku_id} {name} at {dc}")
        print(f"  demand     {d.mean_daily:.1f} a day, std dev {d.std_daily:.1f}")
        print(f"  promised   {lt.promised_days:.0f} days")
        print(
            f"  observed   mean {lt.observed_days.mean():.1f}, std dev "
            f"{lt.observed_days.std(ddof=1):.1f}, median {p50:.0f}, 90th percentile {p90:.0f}, "
            f"worst {lt.observed_days.max():.0f}  ({len(lt.observed_days)} receipts, "
            f"{lt.open_overdue} open and overdue)"
        )
        print(f"  {'method':<22}{'safety stock':>13}{'reorder point':>15}{'real service':>14}")
        for label, buffer in [
            ("promised lead time", buffer_from_promise(*d, lt.promised_days, target)),
            ("mean and std dev", buffer_from_mean_and_std(*d, lt.observed_days, target)),
            ("full distribution", buffer_from_distribution(*d, lt.observed_days, target)),
        ]:
            service = service_from_reorder_point(buffer.reorder_point, *d, lt.observed_days)
            print(
                f"  {label:<22}{ceil(buffer.safety_stock):>13,}"
                f"{ceil(buffer.reorder_point):>15,}{service:>14.1%}"
            )
        print()

    pairs = con.execute(
        """
        SELECT DISTINCT o.sku_id, o.dest FROM orders_receipts o
        JOIN sku_master s USING (sku_id) WHERE s.category <> 'seasonal' ORDER BY ALL
        """
    ).fetchall()
    real = []
    for sku_id, dc in pairs:
        d, lt = demand(con, sku_id, dc), lead_times(con, sku_id, dc, AS_OF)
        rop = buffer_from_promise(*d, lt.promised_days, target).reorder_point
        real.append(service_from_reorder_point(rop, *d, lt.observed_days))
    real = np.array(real)
    print(f"All {len(real)} non-seasonal SKU and DC pairs, planned on promised lead times:")
    print(f"  {np.sum(real < target - 0.05)} pairs fall more than 5 points short of {target:.0%}")
    print(f"  median real service {np.median(real):.1%}, lowest {real.min():.1%}")


if __name__ == "__main__":
    main()
