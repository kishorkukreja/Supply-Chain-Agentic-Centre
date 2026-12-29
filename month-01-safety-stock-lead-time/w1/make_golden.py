"""Work out golden.json a second way: from the CSV files, with the standard library only.

It shares no code with the solver, so when the two agree, a mistake would have to be made twice.

Run:  uv run python month-01-safety-stock-lead-time/w1/make_golden.py
"""

import csv
import json
from datetime import date
from pathlib import Path
from statistics import NormalDist, mean, stdev

HERE = Path(__file__).parent
DATA = HERE / "data"
CASES = [("NF-CH-009", "RTM", 0.98), ("NF-CH-014", "RTM", 0.95), ("NF-AM-012", "RTM", 0.92)]


def read(name: str) -> list[dict[str, str]]:
    with open(DATA / f"{name}.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def days_between(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def abc_letter(sku: str, issues: list[dict], cost: dict[str, float], recent: set[str]) -> str:
    value = dict.fromkeys(cost, 0.0)
    for r in issues:
        if r["week_start"] in recent:
            units = int(r["units_shipped"]) + int(r["units_shorted"])
            value[r["sku_id"]] += units * cost[r["sku_id"]]
    bigger = sum(v for v in value.values() if v > value[sku]) / sum(value.values())
    return "A" if bigger < 0.80 else "B" if bigger < 0.95 else "C"


def real_service(reorder_point: float, d: float, sd: float, waits: list[int]) -> float:
    return mean(NormalDist(d * w, sd * w**0.5).cdf(reorder_point) for w in waits)


def main() -> None:
    orders, issues = read("orders_receipts"), read("outbound_issues")
    cost = {r["sku_id"]: float(r["unit_cost_usd"]) for r in read("sku_master")}
    recent = set(sorted({r["week_start"] for r in issues})[-52:])
    golden = []
    for sku, dc, target in CASES:
        lines = [r for r in orders if r["sku_id"] == sku and r["dest"] == dc]
        promised = days_between(lines[0]["order_date"], lines[0]["promised_date"])
        waits = [
            days_between(r["order_date"], r["receipt_date"]) for r in lines if r["receipt_date"]
        ]
        weekly = [
            int(r["units_shipped"]) + int(r["units_shorted"])
            for r in issues
            if (r["sku_id"], r["location_id"]) == (sku, dc) and r["week_start"] in recent
        ]
        d, sd = mean(weekly) / 7, stdev(weekly) / 7**0.5
        variation = stdev(weekly) / mean(weekly)

        today = NormalDist().inv_cdf(0.95) * sd * promised**0.5
        spread = (mean(waits) * sd**2 + d**2 * stdev(waits) ** 2) ** 0.5
        textbook = NormalDist().inv_cdf(target) * spread
        low, high = 0.0, 1_000_000.0
        for _ in range(100):
            middle = (low + high) / 2
            low, high = (
                (middle, high) if real_service(middle, d, sd, waits) < target else (low, middle)
            )

        golden.append(
            {
                "sku_id": sku,
                "dc": dc,
                "item_class": abc_letter(sku, issues, cost, recent)
                + ("X" if variation <= 0.25 else "Y" if variation <= 0.40 else "Z"),
                "target": target,
                "mean_daily": round(d, 4),
                "std_daily": round(sd, 4),
                "promised_days": promised,
                "receipts": len(waits),
            }
            | {
                name: {
                    "safety_stock": round(reorder_point - d * wait, 2),
                    "reorder_point": round(reorder_point, 2),
                    "real_service": round(real_service(reorder_point, d, sd, waits), 4),
                }
                for name, wait, reorder_point in [
                    ("today", promised, d * promised + today),
                    ("mean_and_std", mean(waits), d * mean(waits) + textbook),
                    ("distribution", mean(waits), low),
                ]
            }
        )
    (HERE / "golden.json").write_text(json.dumps(golden, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
