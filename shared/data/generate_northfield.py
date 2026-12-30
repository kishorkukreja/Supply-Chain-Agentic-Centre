"""Generate the Northfield Pantry dataset. Every company, supplier and number is fictional.

Run:  uv run python -m shared.data.generate_northfield

Northfield reorders on the lead time each supplier promises. Suppliers then deliver on their
own schedule. The shortages in `outbound_issues` come out of that gap; nobody typed them in.
"""

import shutil
import zlib
from collections import deque
from datetime import date, timedelta
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd
from scipy.stats import norm

from shared.schemas.northfield import (
    TABLES,
    InventorySnapshot,
    Location,
    OrderReceipt,
    OutboundIssue,
    Row,
    Sku,
)

SEED = 2027
START = date(2024, 12, 30)  # a Monday
WEEKS = 104
DAYS = WEEKS * 7
AS_OF = START + timedelta(days=DAYS - 1)  # Sunday 27 December 2026
DATA_DIR = Path(__file__).parent / "northfield"
REPO = Path(__file__).parents[2]
# Every week folder carries its own copy of the tables it uses, as CSV files in data/.
WEEK_TABLES = {
    "month-01-safety-stock-lead-time/w1": ["sku_master", "orders_receipts", "outbound_issues"],
    "month-01-safety-stock-lead-time/w2": [
        "sku_master",
        "orders_receipts",
        "outbound_issues",
        "inventory_snapshots",
    ],
}


def rng_for(*key: str) -> np.random.Generator:
    """One independent random stream per key, so new tables and SKUs never change old ones."""
    return np.random.default_rng([SEED, zlib.crc32(":".join(key).encode())])


class Supplier(NamedTuple):
    supplier_id: str
    country: str
    promised_days: int
    behaviour: str


SUPPLIERS = [
    Supplier("SUP-01", "NL", 10, "reliable"),
    Supplier("SUP-02", "DE", 12, "reliable"),
    Supplier("SUP-03", "ES", 14, "slow"),
    Supplier("SUP-04", "IT", 16, "reliable"),
    Supplier("SUP-05", "TR", 21, "erratic"),
    Supplier("SUP-06", "TR", 21, "slow"),
    Supplier("SUP-07", "IN", 42, "erratic"),
    Supplier("SUP-08", "IN", 40, "slow"),
    Supplier("SUP-09", "VN", 45, "erratic"),
    Supplier("SUP-10", "VN", 45, "reliable"),
    Supplier("SUP-11", "MX", 28, "erratic"),
    Supplier("SUP-12", "ES", 14, "reliable"),
]
SUPPLIER_BY_ID = {s.supplier_id: s for s in SUPPLIERS}

LOCATIONS = [
    Location(location_id=i, name=n, type=t, region=r, country=c)
    for i, n, t, r, c in [
        ("PL-LEE", "Leeds plant", "plant", "EMEA", "GB"),
        ("PL-POZ", "Poznan plant", "plant", "EMEA", "PL"),
        ("PL-COL", "Columbus plant", "plant", "AMER", "US"),
        ("RTM", "Rotterdam DC", "DC", "EMEA", "NL"),
        ("ANR", "Antwerp DC", "DC", "EMEA", "BE"),
        ("BHX", "Birmingham DC", "DC", "EMEA", "GB"),
        ("WAW", "Warsaw DC", "DC", "EMEA", "PL"),
        ("MEM", "Memphis DC", "DC", "AMER", "US"),
        ("DFW", "Dallas DC", "DC", "AMER", "US"),
        ("PT-RTM", "Port of Rotterdam", "port", "EMEA", "NL"),
        ("PT-ANR", "Port of Antwerp", "port", "EMEA", "BE"),
        ("PT-FXT", "Port of Felixstowe", "port", "EMEA", "GB"),
        ("PT-SGN", "Port of Ho Chi Minh City", "port", "APAC", "VN"),
        ("PT-HOU", "Port of Houston", "port", "AMER", "US"),
        ("CZ-UKI", "UK and Ireland customers", "customer zone", "EMEA", "GB"),
        ("CZ-BNL", "Benelux customers", "customer zone", "EMEA", "NL"),
        ("CZ-CEE", "Central Europe customers", "customer zone", "EMEA", "PL"),
        ("CZ-USS", "US South customers", "customer zone", "AMER", "US"),
    ]
]
# Extra promised days to reach each DC.
DC_EXTRA_DAYS = {"RTM": 0, "ANR": 1, "BHX": 3, "WAW": 4, "MEM": 12, "DFW": 14}

RANGES = {
    # prefix: (category, storage type, shelf life range in days, product names)
    "AM": (
        "ambient grocery",
        "ambient",
        (270, 720),
        [
            "Tomato passata",
            "Chickpeas",
            "Basmati rice",
            "Olive oil",
            "Red lentils",
            "Penne",
            "Coconut milk",
            "Peanut butter",
            "Oat crackers",
            "Black beans",
            "Soy sauce",
            "Honey",
            "Granola",
            "Sunflower seeds",
            "Curry paste",
            "Rice noodles",
            "Salsa",
            "Green olives",
        ],
    ),
    "CH": (
        "chilled",
        "chilled",
        (150, 240),
        [
            "Feta block",
            "Halloumi",
            "Hummus",
            "Greek yoghurt",
            "Butter",
            "Mozzarella",
            "Pesto",
            "Tzatziki",
            "Paneer",
            "Salami",
            "Chorizo",
            "Tofu",
            "Kimchi",
            "Spring roll wrappers",
        ],
    ),
    "SE": (
        "seasonal",
        "ambient",
        (240, 540),
        [
            "Mince pies",
            "Gingerbread",
            "Panettone",
            "Mulled spice",
            "Iced tea",
            "Lemonade",
            "BBQ marinade",
            "Marshmallows",
        ],
    ),
}
DAILY_DEMAND = {"fast": (160, 420), "medium": (25, 60), "slow": (8, 25)}  # units per DC per day
POLICY_SERVICE_LEVEL = 0.95  # what Northfield believes it is buying


def build_skus() -> tuple[list[Sku], dict[str, str]]:
    """The products, and how fast each one sells. ABC classes come later, from real sales."""
    skus, speeds = [], {}
    for prefix, (category, storage, shelf_life, names) in RANGES.items():
        for n, name in enumerate(names, start=1):
            sku_id = f"NF-{prefix}-{n:03d}"
            rng = rng_for("sku_master", sku_id)
            skus.append(
                Sku(
                    sku_id=sku_id,
                    sku_name=name,
                    category=category,
                    storage_type=storage,
                    shelf_life_days=int(rng.integers(*shelf_life)),
                    unit_cost_usd=round(float(rng.uniform(6, 42)), 2),
                    weight_kg=round(float(rng.uniform(3, 14)), 1),
                    cube_m3=round(float(rng.uniform(0.008, 0.035)), 4),
                    abc_class="C",
                )
            )
            speeds[sku_id] = str(rng.choice(["fast", "medium", "slow"], p=[0.25, 0.35, 0.40]))
    return skus, speeds


def with_abc_class(skus: list[Sku], issues: list[OutboundIssue]) -> list[Sku]:
    """Rank products by the value customers ordered in the last 52 weeks. A = first 80%, B = 95%."""
    since = START + timedelta(7 * (WEEKS - 52))
    value = dict.fromkeys((s.sku_id for s in skus), 0.0)
    cost = {s.sku_id: s.unit_cost_usd for s in skus}
    for i in issues:
        if i.week_start >= since:
            value[i.sku_id] += (i.units_shipped + i.units_shorted) * cost[i.sku_id]
    total, running, classes = sum(value.values()), 0.0, {}
    for sku_id in sorted(value, key=value.get, reverse=True):
        share_before = running / total
        classes[sku_id] = "A" if share_before < 0.80 else "B" if share_before < 0.95 else "C"
        running += value[sku_id]
    return [s.model_copy(update={"abc_class": classes[s.sku_id]}) for s in skus]


def actual_lead_time(promised: int, behaviour: str, rng: np.random.Generator) -> int:
    match behaviour:
        case "reliable":  # lands on the promise, give or take a day or two
            days = promised + rng.normal(0, 1.2)
        case "slow":  # consistently later than promised
            days = promised * 1.25 + rng.normal(0, 1.8)
        case "erratic":  # usually near the promise, sometimes very late
            days = promised * 0.95 + rng.gamma(2, 0.04 * promised)
            if rng.random() < 0.18:
                days += promised * rng.uniform(0.35, 0.75)
        case _:
            raise ValueError(f"unknown supplier behaviour: {behaviour}")
    return max(2, round(days))


def replenish(
    sku: Sku, speed: str, dc: str, supplier: Supplier
) -> tuple[list[OrderReceipt], list[OutboundIssue], list[InventorySnapshot]]:
    """Run one SKU at one DC, day by day, on a reorder point set from promised lead times."""
    rng = rng_for("replenish", sku.sku_id, dc)
    mean = rng.uniform(*DAILY_DEMAND[speed])
    cv = rng.uniform(0.45, 0.85)
    promised = supplier.promised_days + DC_EXTRA_DAYS[dc]

    demand = rng.gamma(1 / cv**2, mean * cv**2, DAYS)
    if sku.category == "seasonal":
        peak = rng.integers(0, 365)
        demand *= 1 + 0.6 * np.cos(2 * np.pi * (np.arange(DAYS) - peak) / 365)
    demand = np.rint(demand).astype(int)

    reorder_point = mean * promised + norm.ppf(POLICY_SERVICE_LEVEL) * mean * cv * promised**0.5
    order_qty = int(np.ceil(mean * rng.uniform(18, 26) / 10) * 10)

    lots = deque(
        [
            [
                f"LOT-{sku.sku_id[3:]}-{dc}-000",
                START + timedelta(sku.shelf_life_days),
                round(reorder_point) + order_qty // 2,
            ]
        ]
    )
    open_orders: list[dict] = []
    orders, issues, snapshots = [], [], []
    shipped = shorted = 0

    for day in range(DAYS):
        today = START + timedelta(day)

        for order in [o for o in open_orders if o["arrives"] == day]:
            open_orders.remove(order)
            full = rng.random() > 0.08
            received = order["qty"] if full else int(order["qty"] * rng.uniform(0.85, 0.98))
            lots.append([order["lot"], today + timedelta(sku.shelf_life_days), received])
            orders.append(order["row"] | {"receipt_date": today, "qty_received": received})

        wanted = int(demand[day])
        while wanted and lots:
            take = min(wanted, lots[0][2])
            lots[0][2] -= take
            wanted -= take
            shipped += take
            if lots[0][2] == 0:
                lots.popleft()
        shorted += wanted

        on_hand = sum(lot[2] for lot in lots)
        while on_hand + sum(o["qty"] for o in open_orders) <= reorder_point:
            n = len(orders) + len(open_orders) + 1
            lead_time = actual_lead_time(promised, supplier.behaviour, rng)
            open_orders.append(
                {
                    "arrives": day + lead_time,
                    "departs": day + round(lead_time * 0.3),
                    "qty": order_qty,
                    "lot": f"LOT-{sku.sku_id[3:]}-{dc}-{n:03d}",
                    "row": {
                        "po_id": f"PO-{sku.sku_id[3:]}-{dc}-{n:03d}",
                        "supplier_id": supplier.supplier_id,
                        "origin_country": supplier.country,
                        "sku_id": sku.sku_id,
                        "dest": dc,
                        "order_date": today,
                        "promised_date": today + timedelta(promised),
                        "receipt_date": None,
                        "qty_ordered": order_qty,
                        "qty_received": 0,
                    },
                }
            )

        if day % 7 == 6:
            key = {"sku_id": sku.sku_id, "location_id": dc, "week_start": today - timedelta(6)}
            issues.append(OutboundIssue(**key, units_shipped=shipped, units_shorted=shorted))
            snapshots.append(
                InventorySnapshot(
                    **key,
                    on_hand=on_hand,
                    on_order=sum(o["qty"] for o in open_orders),
                    allocated=int(on_hand * rng.uniform(0, 0.2)),
                    in_transit=sum(o["qty"] for o in open_orders if o["departs"] <= day),
                    lot_id=lots[0][0] if lots else None,
                    expiry_date=lots[0][1] if lots else None,
                )
            )
            shipped = shorted = 0

    orders += [o["row"] for o in open_orders]
    return [OrderReceipt(**o) for o in sorted(orders, key=lambda o: o["po_id"])], issues, snapshots


# The Month 12 Decision Box example uses this SKU at these two DCs, sourced from Vietnam.
PINNED = {"NF-CH-014": ("SUP-09", ["RTM", "ANR", "BHX"])}


def sourcing(sku: Sku) -> tuple[Supplier, list[str]]:
    if sku.sku_id in PINNED:
        supplier_id, dcs = PINNED[sku.sku_id]
        return SUPPLIER_BY_ID[supplier_id], dcs
    rng = rng_for("sourcing", sku.sku_id)
    supplier = SUPPLIERS[rng.integers(len(SUPPLIERS))]
    return supplier, sorted(str(d) for d in rng.choice(list(DC_EXTRA_DAYS), 3, replace=False))


def build() -> dict[str, list[Row]]:
    skus, speeds = build_skus()
    tables: dict[str, list[Row]] = {name: [] for name in TABLES}
    tables["locations"] = LOCATIONS
    for sku in skus:
        supplier, dcs = sourcing(sku)
        for dc in dcs:
            orders, issues, snapshots = replenish(sku, speeds[sku.sku_id], dc, supplier)
            tables["orders_receipts"] += orders
            tables["outbound_issues"] += issues
            tables["inventory_snapshots"] += snapshots
    tables["sku_master"] = with_abc_class(skus, tables["outbound_issues"])
    return tables


def to_frame(name: str, rows: list[Row]) -> pd.DataFrame:
    return pd.DataFrame([r.model_dump() for r in rows], columns=list(TABLES[name].model_fields))


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for name, rows in build().items():
        frame = to_frame(name, rows)
        frame.to_parquet(DATA_DIR / f"{name}.parquet", index=False)
        frame.to_csv(DATA_DIR / f"{name}.csv", index=False, lineterminator="\n")
        print(f"{name:<22}{len(frame):>7,} rows")
    for week, names in WEEK_TABLES.items():
        folder = REPO / week / "data"
        folder.mkdir(exist_ok=True)
        for name in names:
            shutil.copyfile(DATA_DIR / f"{name}.csv", folder / f"{name}.csv")
        print(f"copied {len(names)} tables to {week}/data")


if __name__ == "__main__":
    main()
