"""Follow the Week 2 tutorial step by step on Northfield's data.

Run:  uv run python month-01-safety-stock-lead-time/w2/report.py
"""

from datetime import date, timedelta

import numpy as np
from backtest import backtest
from classify import classify
from cover import chance_of_lasting_until, first_arrival, remaining_waits
from history import demand, lead_times
from inventory_tools import DATA, call
from orders import open_orders
from safety_stock import chance_of_lasting

from shared.data.generate_northfield import AS_OF
from shared.utils.loaders import connect

SKU, DC = "NF-CH-014", "BHX"  # spring roll wrappers in Birmingham
LATE_PO = "PO-CH-014-BHX-030"
SUNDAYS = [date(2025, 12, 28) + timedelta(weeks=n) for n in range(52)]


def main() -> None:
    con = connect(DATA)
    items = classify(con)
    cover = call(con, "projected_cover", {"sku_id": SKU, "dc": DC})
    orders = open_orders(con, SKU, DC, AS_OF)
    d = demand(con, SKU, DC)
    observed = lead_times(con, SKU, DC, AS_OF).observed_days
    name = items[SKU, DC].sku_name

    print(f"STEP 1. What the inventory system says: {name} at {DC} on {AS_OF}")
    print(f"  on hand            {cover.on_hand_units:>7,}")
    print(f"  on order           {cover.on_order_units:>7,}")
    print(f"  inventory position {cover.inventory_position_units:>7,}")
    print(f"  reorder point      {cover.todays_reorder_point_units:>7,}")
    print(f"  the shelf lasts    {cover.shelf_days:>7.1f} days at average demand")

    print("\nSTEP 2. What is really on order")
    print(f"  {'order':<20}{'units':>7}{'ordered':>13}{'promised':>13}{'waited':>8}{'late':>6}")
    for o in orders:
        print(
            f"  {o.po_id:<20}{o.qty:>7,}{o.order_date!s:>13}{o.promised_date!s:>13}"
            f"{o.days_waited:>8}{o.days_late:>6}"
        )

    print(f"\nSTEP 3. How much longer will {LATE_PO} take?")
    late = next(o for o in orders if o.po_id == LATE_PO)
    waits = remaining_waits(observed, late.days_waited)
    longer = np.sort(observed[observed > late.days_waited])
    print(f"  It has waited {late.days_waited} days and is {late.days_late} days late.")
    print(f"  {len(longer)} of {len(observed)} past orders took longer than that:")
    print("    took            " + "".join(f"{x:>4.0f}" for x in longer))
    print("    days still left " + "".join(f"{x:>4.0f}" for x in np.sort(waits)))
    print(f"  Expected days still to wait: {waits.mean():.1f}")

    print("\nSTEP 4. Will the shelf last until something arrives?")
    arrivals = first_arrival([remaining_waits(observed, o.days_waited) for o in orders])
    print(f"  {'first order lands in':<22}{'probability':>12}{'shelf lasts':>13}")
    for days, probability in arrivals:
        lasts = chance_of_lasting(cover.on_hand_units, *d, [days])[0]
        print(f"  {f'{days:.0f} days':<22}{probability:>12.1%}{lasts:>13.1%}")
    print(
        f"  Expected first arrival in {cover.first_arrival_days:.1f} days. "
        f"Chance the shelf lasts: {cover.chance_of_lasting:.1%}, "
        f"target {cover.service_target:.0%}."
    )

    print("\nSTEP 5. Every non-seasonal item with a late order")
    print("  'tomorrow' assumes a late order lands tomorrow and others land as promised.")
    print(
        f"  {'item':<22}{'dc':<5}{'class':<7}{'on hand':>8}{'target':>8}"
        f"{'tomorrow: days':>16}{'lasts':>7}{'history: days':>15}{'lasts':>7}{'status':>9}"
    )
    with_late = safe_if_tomorrow = hidden = 0
    for (sku_id, dc), item in sorted(items.items()):
        if item.category == "seasonal":
            continue
        open_now = open_orders(con, sku_id, dc, AS_OF)
        if not any(o.days_late for o in open_now):
            continue
        answer = call(con, "projected_cover", {"sku_id": sku_id, "dc": dc})
        tomorrow = min(max(1, (o.promised_date - AS_OF).days) for o in open_now)
        naive = chance_of_lasting_until(
            [(tomorrow, 1.0)], answer.on_hand_units, *demand(con, sku_id, dc)
        )
        with_late += 1
        safe_if_tomorrow += naive >= item.service_target
        hidden += naive >= item.service_target and answer.status == "at risk"
        print(
            f"  {item.sku_name:<22}{dc:<5}{item.item_class:<7}{answer.on_hand_units:>8,}"
            f"{item.service_target:>8.0%}{tomorrow:>16}{naive:>7.0%}"
            f"{_optional(answer.first_arrival_days, '.1f'):>15}"
            f"{_optional(answer.chance_of_lasting, '.0%'):>7}"
            f"{answer.status:>9}"
        )
    print(f"  {with_late} items have a late order.")
    print(f"  {safe_if_tomorrow} meet their target if the late order lands tomorrow.")
    print(f"  {hidden} of those {safe_if_tomorrow} are at risk.")

    print("\nSTEP 6. Deliveries that arrive short")
    print(
        f"  {'':<22}{'receipts':>9}{'short':>7}{'missing when short':>20}"
        f"{'late, short ones':>18}{'late, all':>11}"
    )
    for label, sku_id, dc in [
        ("all items", None, None),
        ("basmati rice at RTM", "NF-AM-003", "RTM"),
    ]:
        receipts, short, missing, late_short, late_all = con.execute(
            """
            SELECT count(*),
                   count(*) FILTER (qty_received < qty_ordered),
                   avg(1 - qty_received / qty_ordered) FILTER (qty_received < qty_ordered),
                   avg((receipt_date > promised_date)::INT)
                       FILTER (qty_received < qty_ordered),
                   avg((receipt_date > promised_date)::INT)
            FROM orders_receipts
            WHERE receipt_date IS NOT NULL
              AND sku_id = coalesce($sku, sku_id) AND dest = coalesce($dc, dest)
            """,
            {"sku": sku_id, "dc": dc},
        ).fetchone()
        print(
            f"  {label:<22}{receipts:>9,}{short:>7,}{_optional(missing, '.1%'):>20}"
            f"{_optional(late_short, '.0%'):>18}{late_all:>11.0%}"
        )

    print("\nSTEP 7. Backtest: would this have worked over the past year?")
    cases = backtest(con, SUNDAYS)
    known = [c for c in cases if c.estimated_days is not None]
    estimate = np.array([c.estimated_days for c in known])
    actual = np.array([c.actual_days for c in known])
    print(
        f"  Late orders on {len(SUNDAYS)} Sundays, {SUNDAYS[0]} to {SUNDAYS[-1]}, "
        "using only receipts known that night."
    )
    print(f"  cases                              {len(known):>6}")
    print(f"  different orders                   {len({c.po_id for c in known}):>6}")
    print(f"  mean estimated wait, days          {estimate.mean():>6.2f}")
    print(f"  mean actual wait, days             {actual.mean():>6.2f}")
    print(f"  average miss of the estimate, days {np.abs(estimate - actual).mean():>6.2f}")
    print(f"  average miss of 'tomorrow', days   {np.abs(1 - actual).mean():>6.2f}")
    print(f"  cases with no similar past order   {len(cases) - len(known):>6}")


def _optional(value: float | None, spec: str) -> str:
    return "-" if value is None else format(value, spec)


if __name__ == "__main__":
    main()
