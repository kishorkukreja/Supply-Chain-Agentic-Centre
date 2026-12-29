import json
from pathlib import Path

import numpy as np
import pytest
from classify import SERVICE_TARGET, classify
from history import demand, lead_times
from safety_stock import (
    buffer_from_distribution,
    buffer_from_mean_and_std,
    buffer_from_promise,
    service_from_reorder_point,
)

from shared.data.generate_northfield import AS_OF
from shared.utils.loaders import connect

# make_golden.py works these out from the CSV files with the Python standard library alone:
# no SciPy, no DuckDB and none of the solver's code. The two routes have to agree.
GOLDEN = json.loads((Path(__file__).parent / "golden.json").read_text())


@pytest.fixture(scope="module")
def con():
    return connect(Path(__file__).parent / "data")


def test_formulas_match_a_case_you_can_check_by_hand():
    # Demand 100 a day, sigma 20. Promised 16 days. Received in 13, 16 and 19: mean 16, sigma 3.
    # Promise:      1.644854 * 20 * sqrt(16)                    = 131.59
    # Mean and std: 1.644854 * sqrt(16 * 20^2 + 100^2 * 3^2)    = 510.70
    promise = buffer_from_promise(100, 20, 16, 0.95)
    textbook = buffer_from_mean_and_std(100, 20, [13, 16, 19], 0.95)
    assert promise.safety_stock == pytest.approx(131.59, abs=0.005)
    assert promise.reorder_point == pytest.approx(1731.59, abs=0.005)
    assert textbook.safety_stock == pytest.approx(510.70, abs=0.005)
    assert textbook.reorder_point == pytest.approx(2110.70, abs=0.005)


@pytest.mark.parametrize("case", GOLDEN, ids=lambda c: f"{c['sku_id']}-{c['dc']}")
def test_northfield_golden_numbers(con, case):
    key = case["sku_id"], case["dc"]
    item = classify(con)[key]
    d = demand(con, *key)
    lt = lead_times(con, *key, AS_OF)
    target = item.service_target
    assert (item.item_class, target) == (case["item_class"], case["target"])
    assert d == pytest.approx((case["mean_daily"], case["std_daily"]), abs=1e-4)
    assert len(lt.observed_days) == case["receipts"]
    assert lt.promised_days == case["promised_days"]

    for name, buffer in {
        "today": buffer_from_promise(*d, lt.promised_days, 0.95),
        "mean_and_std": buffer_from_mean_and_std(*d, lt.observed_days, target),
        "distribution": buffer_from_distribution(*d, lt.observed_days, target),
    }.items():
        want = case[name]
        service = service_from_reorder_point(buffer.reorder_point, *d, lt.observed_days)
        assert buffer.safety_stock == pytest.approx(want["safety_stock"], abs=0.01), name
        assert buffer.reorder_point == pytest.approx(want["reorder_point"], abs=0.01), name
        assert service == pytest.approx(want["real_service"], abs=1e-4), name


def test_classes_match_the_item_master_and_all_have_a_target(con):
    master = dict(con.execute("SELECT sku_id, abc_class FROM sku_master").fetchall())
    items = classify(con)
    assert len(items) == 120
    for (sku_id, _), item in items.items():
        assert item.item_class[0] == master[sku_id]
        assert item.item_class in SERVICE_TARGET


def test_a_shorter_window_uses_only_the_latest_weeks(con):
    units = [
        row[0]
        for row in con.execute(
            """SELECT units_shipped + units_shorted FROM outbound_issues
               WHERE sku_id = 'NF-SE-001' AND location_id = 'ANR' ORDER BY week_start"""
        ).fetchall()
    ]
    for weeks in (13, 26, 52):
        expected = sum(units[-weeks:]) / weeks / 7
        assert demand(con, "NF-SE-001", "ANR", weeks).mean_daily == pytest.approx(expected)


def test_methods_agree_when_suppliers_keep_their_promise():
    promise = buffer_from_promise(100, 20, 16, 0.95)
    steady = [16, 16, 16]
    assert buffer_from_mean_and_std(100, 20, steady, 0.95) == pytest.approx(promise)
    assert buffer_from_distribution(100, 20, steady, 0.95) == pytest.approx(promise)


def test_reorder_point_covers_the_target_share_of_simulated_orders():
    """Draw 200,000 replenishments and count how many arrive before the shelf is empty."""
    days = np.array([40, 42, 45, 45, 47, 48, 50, 72, 75])
    buffer = buffer_from_distribution(26, 18, days, 0.95)
    rng = np.random.default_rng(1)
    drawn = rng.choice(days, 200_000)
    used = rng.normal(26 * drawn, 18 * np.sqrt(drawn))
    assert np.mean(used <= buffer.reorder_point) == pytest.approx(0.95, abs=0.003)


def test_open_orders_are_counted_but_not_measured(con):
    received, still_open = con.execute(
        """SELECT count(receipt_date), count(*) FILTER (receipt_date IS NULL)
           FROM orders_receipts WHERE sku_id = 'NF-CH-014' AND dest = 'RTM'"""
    ).fetchone()
    lt = lead_times(con, "NF-CH-014", "RTM", AS_OF)
    assert still_open == 2
    assert len(lt.observed_days) == received
    assert lt.open_overdue == 1


def test_too_little_history_is_refused(con):
    with pytest.raises(ValueError, match="0 receipts"):
        lead_times(con, "NF-CH-014", "NOWHERE", AS_OF)
    with pytest.raises(ValueError, match="0 weeks"):
        demand(con, "NF-CH-014", "NOWHERE")
    with pytest.raises(ValueError, match="104 weeks"):
        demand(con, "NF-CH-014", "RTM", weeks=200)


@pytest.mark.parametrize(
    "args",
    [
        (-1, 20, [16, 17], 0.95),
        (100, 0, [16, 17], 0.95),
        (100, float("nan"), [16, 17], 0.95),
        (100, 20, [], 0.95),
        (100, 20, [16, 0], 0.95),
        (100, 20, [16, 17], 1.0),
        (100, 20, [16, 17], 95),
    ],
)
def test_impossible_inputs_are_refused(args):
    with pytest.raises(ValueError):
        buffer_from_mean_and_std(*args)
    with pytest.raises(ValueError):
        buffer_from_distribution(*args)
