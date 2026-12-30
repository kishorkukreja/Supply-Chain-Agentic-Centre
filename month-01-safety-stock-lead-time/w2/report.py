"""Follow the Week 2 tutorial step by step on Northfield's data.

Run:  uv run python month-01-safety-stock-lead-time/w2/report.py
"""

import sys
from datetime import timedelta

import duckdb
import numpy as np
from backtest import backtest
from classify import classify
from cover import chance_of_lasting_until, first_arrival, remaining_waits
from history import demand, lead_times
from inventory_tools import DATA, TOOLS, call
from orders import data_date, open_orders
from port_notices import BY_SEA, read_notices
from safety_stock import chance_of_lasting

from shared.utils.loaders import connect

SKU, DC = "NF-CH-014", "BHX"  # spring roll wrappers in Birmingham
WEEKS_TESTED = 52


def main() -> None:
    con = connect(DATA)
    items = classify(con)
    today = data_date(con)
    sundays = [today - timedelta(weeks=n) for n in range(WEEKS_TESTED, 0, -1)]
    cover = call(con, "projected_cover", {"sku_id": SKU, "dc": DC})
    orders = open_orders(con, SKU, DC, today)
    d = demand(con, SKU, DC)
    observed = lead_times(con, SKU, DC, today).observed_days
    name = items[SKU, DC].sku_name

    print(f"STEP 1. What the inventory system says: {name} at {DC} on {today}")
    print(f"  on hand            {cover.on_hand_units:>7,}")
    print(f"  on order           {cover.on_order_units:>7,}")
    print(f"  inventory position {cover.inventory_position_units:>7,}")
    print(f"  reorder point      {cover.todays_reorder_point_units:>7,}")
    print(f"  the shelf lasts    {cover.shelf_days:>7.1f} days at {d.mean_daily:.1f} units a day")

    open_all, late_all_items = con.execute(
        """SELECT count(*), count(*) FILTER (promised_date < $today)
           FROM orders_receipts WHERE receipt_date IS NULL""",
        {"today": today},
    ).fetchone()
    print("\nSTEP 2. What is really on order")
    print(f"  All products: {open_all} open orders, {late_all_items} past their promised date")
    print(f"  {'order':<20}{'units':>7}{'ordered':>13}{'promised':>13}{'waited':>8}{'late':>6}")
    for o in orders:
        print(
            f"  {o.po_id:<20}{o.qty:>7,}{o.order_date!s:>13}{o.promised_date!s:>13}"
            f"{o.days_waited:>8}{o.days_late:>6}"
        )

    late = max(orders, key=lambda o: o.days_late)
    print(f"\nSTEP 3. How much longer will {late.po_id} take?")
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
        open_now = open_orders(con, sku_id, dc, today)
        if not any(o.days_late for o in open_now):
            continue
        answer = call(con, "projected_cover", {"sku_id": sku_id, "dc": dc})
        tomorrow = min(max(1, (o.promised_date - today).days) for o in open_now)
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
    everyday = [key for key, item in items.items() if item.category != "seasonal"]
    at_risk = sum(
        call(con, "projected_cover", {"sku_id": s, "dc": d}).status == "at risk"
        for s, d in everyday
    )
    print(f"  Late order or not, {at_risk} of all {len(everyday)} non-seasonal items are at risk.")

    print("\nSTEP 6. Deliveries that arrive short")
    print(
        f"  {'':<22}{'receipts':>9}{'short':>7}{'missing when short':>20}"
        f"{'late, short ones':>18}{'late, all':>11}{'units arrived':>15}"
    )
    for label, sku_id, dc in [
        ("all items", None, None),
        ("basmati rice at RTM", "NF-AM-003", "RTM"),
    ]:
        receipts, short, missing, late_short, late_all, arrived = con.execute(
            """
            SELECT count(*),
                   count(*) FILTER (qty_received < qty_ordered),
                   avg(1 - qty_received / qty_ordered) FILTER (qty_received < qty_ordered),
                   avg((receipt_date > promised_date)::INT)
                       FILTER (qty_received < qty_ordered),
                   avg((receipt_date > promised_date)::INT),
                   sum(qty_received) / sum(qty_ordered)
            FROM orders_receipts
            WHERE receipt_date IS NOT NULL
              AND sku_id = coalesce($sku, sku_id) AND dest = coalesce($dc, dest)
            """,
            {"sku": sku_id, "dc": dc},
        ).fetchone()
        print(
            f"  {label:<22}{receipts:>9,}{short:>7,}{_optional(missing, '.1%'):>20}"
            f"{_optional(late_short, '.0%'):>18}{late_all:>11.0%}{arrived:>15.1%}"
        )

    print("\nSTEP 7. The three tools")
    for tool in TOOLS.values():
        print(f"  {tool.name}: {tool.description}")

    print("\nSTEP 8. A real port delay, tested on Northfield's orders")
    dcs = {dc for _, dc in items}
    try:
        notices = read_notices()
    except ValueError as error:
        sys.exit(f"  {error}")
    for notice in notices:
        if notice.dc not in dcs:
            sys.exit(f"  No DC called {notice.dc}. Choose one of: {', '.join(sorted(dcs))}.")
        print(f"  {notice.publisher}, {notice.as_of}: {notice.what_is_late}")
        print(f"  running {notice.min_days:g} to {notice.max_days:g} days late. {notice.url}")
        what_if = [0, notice.min_days, notice.max_days]
        print(
            f"  {'item, by sea to ' + notice.dc:<26}{'on hand':>8}{'target':>8}"
            + "".join(f"{f'+{days:g} days':>9}" for days in what_if)
        )
        for sku_id in _skus_by_sea(con, notice.dc):
            if items[sku_id, notice.dc].category == "seasonal":
                continue
            query = {"sku_id": sku_id, "dc": notice.dc}
            answers = [call(con, "projected_cover", query | {"extra_days": x}) for x in what_if]
            print(
                f"  {items[sku_id, notice.dc].sku_name:<26}{answers[0].on_hand_units:>8,}"
                f"{answers[0].service_target:>8.0%}"
                + "".join(f"{_optional(a.chance_of_lasting, '.0%'):>9}" for a in answers)
            )

    print("\nSTEP 9. Backtest: would this have worked over the past year?")
    cases = backtest(con, sundays)
    known = [c for c in cases if c.estimated_days is not None]
    estimate = np.array([c.estimated_days for c in known])
    actual = np.array([c.actual_days for c in known])
    print(
        f"  Late orders on {len(sundays)} Sundays, {sundays[0]} to {sundays[-1]}, "
        "using only receipts known that night."
    )
    print(f"  cases                              {len(known):>6}")
    print(f"  different orders                   {len({c.po_id for c in known}):>6}")
    print(f"  mean estimated wait, days          {estimate.mean():>6.2f}")
    print(f"  mean actual wait, days             {actual.mean():>6.2f}")
    print(f"  average miss of the estimate, days {np.abs(estimate - actual).mean():>6.2f}")
    print(f"  average miss of 'tomorrow', days   {np.abs(1 - actual).mean():>6.2f}")
    print(f"  cases with no similar past order   {len(cases) - len(known):>6}")


def _skus_by_sea(con: duckdb.DuckDBPyConnection, dc: str) -> list[str]:
    """Products with an open order to this DC from a country that ships by sea."""
    rows = con.execute(
        """SELECT DISTINCT sku_id FROM orders_receipts
           WHERE dest = $dc AND receipt_date IS NULL AND origin_country IN $by_sea
           ORDER BY sku_id""",
        {"dc": dc, "by_sea": sorted(BY_SEA)},
    ).fetchall()
    return [row[0] for row in rows]


def _optional(value: float | None, spec: str) -> str:
    return "-" if value is None else format(value, spec)


if __name__ == "__main__":
    main()
