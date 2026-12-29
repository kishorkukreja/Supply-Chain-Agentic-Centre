"""Follow the tutorial step by step on Northfield's data.

Run:  uv run python month-01-safety-stock-lead-time/w1/report.py
"""

from collections import Counter
from math import ceil
from pathlib import Path

import numpy as np
from classify import SERVICE_TARGET, classify
from history import demand, lead_times
from safety_stock import (
    buffer_from_distribution,
    buffer_from_mean_and_std,
    buffer_from_promise,
    chance_of_lasting,
    service_from_reorder_point,
)

from shared.data.generate_northfield import AS_OF, POLICY_SERVICE_LEVEL
from shared.utils.loaders import connect

EXAMPLES = [("NF-CH-009", "RTM"), ("NF-CH-014", "RTM"), ("NF-AM-012", "RTM")]
SEASONAL_EXAMPLE = ("NF-SE-001", "ANR")
TODAY = POLICY_SERVICE_LEVEL  # Northfield uses one service level for every item
WINDOWS = {"3 months": 13, "6 months": 26, "12 months": 52}


def main() -> None:
    con = connect(Path(__file__).parent / "data")
    items = classify(con)
    history = {
        key: (demand(con, *key), lead_times(con, *key, AS_OF))
        for key, item in items.items()
        if item.category != "seasonal"
    }

    print("STEP 1. Classify the items")
    skus = {item.sku_id: item for item in items.values()}.values()
    total = sum(s.yearly_value_usd for s in skus)
    for abc in "ABC":
        group = [s for s in skus if s.item_class[0] == abc]
        share = sum(s.yearly_value_usd for s in group) / total
        print(f"  {abc}: {len(group):>2} of {len(skus)} products, {share:.0%} of yearly value")
    counts = Counter(item.item_class for item in items.values())
    print("  Items at each DC: " + ", ".join(f"{c} {counts[c]}" for c in SERVICE_TARGET))

    print("\nSTEP 2. Give each class a service level")
    print(
        f"  {'item':<28}{'yearly value':>13}{'variation':>11}{'class':>7}{'target':>8}{'today':>7}"
    )
    for key in EXAMPLES:
        i = items[key]
        print(
            f"  {i.sku_name + ' at ' + i.location_id:<28}{i.yearly_value_usd:>13,.0f}"
            f"{i.variation:>11.2f}{i.item_class:>7}{i.service_target:>8.0%}{TODAY:>7.0%}"
        )

    print("\nSTEP 3. Daily demand over the last 3, 6 and 12 months (mean / std dev)")
    print(f"  {'item':<28}" + "".join(f"{w:>15}" for w in WINDOWS) + f"{'3 vs 12':>10}")
    for key in [*EXAMPLES, SEASONAL_EXAMPLE]:
        by_window = [demand(con, *key, weeks) for weeks in WINDOWS.values()]
        cells = "".join(f"{f'{d.mean_daily:.1f} / {d.std_daily:.1f}':>15}" for d in by_window)
        change = by_window[0].mean_daily / by_window[-1].mean_daily - 1
        print(f"  {items[key].sku_name + ' at ' + key[1]:<28}{cells}{change:>+10.0%}")

    print("\nSTEP 4. Lead time, and demand during lead time")
    print(f"  {'item':<28}{'promised':>10}{'mean':>7}{'std dev':>9}{'90th pct':>10}{'worst':>7}")
    for key in EXAMPLES:
        _, lt = history[key]
        days = lt.observed_days
        print(
            f"  {items[key].sku_name + ' at ' + key[1]:<28}{lt.promised_days:>10.0f}"
            f"{days.mean():>7.1f}{days.std(ddof=1):>9.1f}{np.percentile(days, 90):>10.0f}"
            f"{days.max():>7.0f}   ({len(days)} receipts, {lt.open_overdue} open and overdue)"
        )
    print(f"\n  {'units needed while waiting':<28}{'promised':>10}{'mean':>7}{'worst':>9}")
    for key in EXAMPLES:
        d, lt = history[key]
        waits = [lt.promised_days, lt.observed_days.mean(), lt.observed_days.max()]
        need = [d.mean_daily * w for w in waits]
        print(
            f"  {items[key].sku_name + ' at ' + key[1]:<28}{need[0]:>10,.0f}{need[1]:>7,.0f}{need[2]:>9,.0f}"
        )

    print("\nSTEPS 5 TO 7. Size the buffer")
    for key in EXAMPLES:
        d, lt = history[key]
        target = items[key].service_target
        print(f"  {items[key].sku_name} at {key[1]}, target {target:.0%}")
        print(f"    {'method':<34}{'safety stock':>13}{'reorder point':>15}{'real service':>14}")
        buffers = {
            f"today: {TODAY:.0%} on the promise": buffer_from_promise(*d, lt.promised_days, TODAY),
            f"{target:.0%}, mean and std dev": buffer_from_mean_and_std(
                *d, lt.observed_days, target
            ),
            f"{target:.0%}, every lead time": buffer_from_distribution(
                *d, lt.observed_days, target
            ),
        }
        for label, b in buffers.items():
            service = service_from_reorder_point(b.reorder_point, *d, lt.observed_days)
            print(
                f"    {label:<34}{ceil(b.safety_stock):>13,}{ceil(b.reorder_point):>15,}"
                f"{service:>14.1%}"
            )

    key = ("NF-CH-014", "RTM")
    d, lt = history[key]
    waits = [
        np.median(lt.observed_days),
        np.percentile(lt.observed_days, 90),
        lt.observed_days.max(),
    ]
    old = buffer_from_promise(*d, lt.promised_days, TODAY).reorder_point
    new = buffer_from_distribution(*d, lt.observed_days, items[key].service_target).reorder_point
    print(f"\n  Chance that {items[key].sku_name.lower()} last until the delivery")
    print(
        f"    {'delivery takes':<18}{f'reorder at {ceil(old):,}':>18}{f'reorder at {ceil(new):,}':>18}"
    )
    for w, a, b in zip(waits, chance_of_lasting(old, *d, waits), chance_of_lasting(new, *d, waits)):
        print(f"    {f'{w:.0f} days':<18}{a:>18.0%}{b:>18.0%}")

    print(f"\nSTEP 8. All {len(history)} non-seasonal items")
    print(
        f"  {'class':<7}{'items':>6}{'below target today':>20}"
        f"{'safety stock today':>20}{'95% for all':>14}{'class targets':>15}"
    )
    totals = np.zeros(5)
    for abc in "ABC":
        row = np.zeros(5)
        for key, (d, lt) in history.items():
            item = items[key]
            if item.item_class[0] != abc:
                continue
            now = buffer_from_promise(*d, lt.promised_days, TODAY)
            flat = buffer_from_distribution(*d, lt.observed_days, TODAY)
            by_class = buffer_from_distribution(*d, lt.observed_days, item.service_target)
            real = service_from_reorder_point(now.reorder_point, *d, lt.observed_days)
            stock = np.array([b.safety_stock for b in (now, flat, by_class)]) * item.unit_cost_usd
            row += [1, real < item.service_target, *stock]
        totals += row
        print(_line(abc, row))
    print(_line("all", totals))


def _line(label: str, row: np.ndarray) -> str:
    return (
        f"  {label:<7}{row[0]:>6.0f}{row[1]:>20.0f}{row[2]:>20,.0f}{row[3]:>14,.0f}{row[4]:>15,.0f}"
    )


if __name__ == "__main__":
    main()
