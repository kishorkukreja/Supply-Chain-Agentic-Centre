"""Work out golden.json a second way: from the CSV files, with the standard library only.

It shares no code with the tools. It also takes a different route to the first arrival: it
lists every combination of remaining waits and takes the earliest one in each.

Run:  uv run python month-01-safety-stock-lead-time/w2/make_golden.py
"""

import csv
import json
from datetime import date
from itertools import product
from pathlib import Path
from statistics import NormalDist, mean, stdev

HERE = Path(__file__).parent
DATA = HERE / "data"
CASES = [("NF-CH-014", "BHX"), ("NF-AM-002", "RTM"), ("NF-CH-005", "RTM")]


def read(name: str) -> list[dict[str, str]]:
    with open(DATA / f"{name}.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def days_between(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def main() -> None:
    orders, issues = read("orders_receipts"), read("outbound_issues")
    snapshots = read("inventory_snapshots")
    today = max(r["week_start"] for r in snapshots)  # the Monday of the latest week
    as_of = date.fromordinal(date.fromisoformat(today).toordinal() + 6).isoformat()
    recent = set(sorted({r["week_start"] for r in issues})[-52:])

    golden = []
    for sku, dc in CASES:
        lines = [r for r in orders if r["sku_id"] == sku and r["dest"] == dc]
        received = [r for r in lines if r["receipt_date"]]
        still_open = [r for r in lines if not r["receipt_date"]]
        lead_days = [days_between(r["order_date"], r["receipt_date"]) for r in received]
        weekly = [
            int(r["units_shipped"]) + int(r["units_shorted"])
            for r in issues
            if (r["sku_id"], r["location_id"]) == (sku, dc) and r["week_start"] in recent
        ]
        d, sd = mean(weekly) / 7, stdev(weekly) / 7**0.5
        shelf = next(
            int(r["on_hand"])
            for r in snapshots
            if (r["sku_id"], r["location_id"], r["week_start"]) == (sku, dc, today)
        )

        waits = {}
        for r in still_open:
            waited = days_between(r["order_date"], as_of)
            waits[r["po_id"]] = sorted(t - waited for t in lead_days if t > waited)
        firsts = [min(combination) for combination in product(*(w for w in waits.values() if w))]
        lasting = {t: NormalDist(d * t, sd * t**0.5).cdf(shelf) for t in set(firsts)}

        golden.append(
            {
                "sku_id": sku,
                "dc": dc,
                "position": shelf + sum(int(r["qty_ordered"]) for r in still_open),
                "shelf_days": round(shelf / d, 4),
                "remaining_waits": waits,
                "first_arrival_days": round(mean(firsts), 4),
                "chance_of_lasting": round(mean(lasting[t] for t in firsts), 6),
                "received_share": round(
                    sum(int(r["qty_received"]) for r in received)
                    / sum(int(r["qty_ordered"]) for r in received),
                    6,
                ),
            }
        )
    (HERE / "golden.json").write_text(json.dumps(golden, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
