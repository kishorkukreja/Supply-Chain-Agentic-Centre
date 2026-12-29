import json
from pathlib import Path

import numpy as np
import pytest
from history import demand, lead_times
from safety_stock import (
    buffer_from_distribution,
    buffer_from_mean_and_std,
    buffer_from_promise,
    service_from_reorder_point,
)

from shared.data.generate_northfield import AS_OF
from shared.utils.loaders import connect

# golden.json was worked out from the CSV files with the Python standard library alone:
# no SciPy, no DuckDB and none of the solver's code. The two routes have to agree.
GOLDEN = json.loads((Path(__file__).parent / "golden.json").read_text())


@pytest.fixture(scope="module")
def con():
    return connect()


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
    d = demand(con, case["sku_id"], case["dc"])
    lt = lead_times(con, case["sku_id"], case["dc"], AS_OF)
    assert d == pytest.approx((case["mean_daily"], case["std_daily"]), abs=1e-4)
    assert len(lt.observed_days) == case["receipts"]
    assert lt.promised_days == case["promised_days"]

    for name, buffer in {
        "promise": buffer_from_promise(*d, lt.promised_days, 0.95),
        "mean_and_std": buffer_from_mean_and_std(*d, lt.observed_days, 0.95),
        "distribution": buffer_from_distribution(*d, lt.observed_days, 0.95),
    }.items():
        want = case[name]
        service = service_from_reorder_point(buffer.reorder_point, *d, lt.observed_days)
        assert buffer.safety_stock == pytest.approx(want["safety_stock"], abs=0.01), name
        assert buffer.reorder_point == pytest.approx(want["reorder_point"], abs=0.01), name
        assert service == pytest.approx(want["real_service"], abs=1e-4), name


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
