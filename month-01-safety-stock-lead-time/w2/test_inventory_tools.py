import json
from datetime import date
from pathlib import Path

import pytest
from backtest import backtest
from cover import chance_of_lasting_until, first_arrival, remaining_waits
from history import lead_times
from inventory_tools import DATA, TOOLS, call, describe, main
from orders import open_orders
from port_notices import NOTICES, PortNotice, read_notices

from shared.data.generate_northfield import AS_OF
from shared.utils.loaders import connect

# make_golden.py works these out from the CSV files with the Python standard library alone.
GOLDEN = json.loads((Path(__file__).parent / "golden.json").read_text())
WRAPPERS = {"sku_id": "NF-CH-014", "dc": "BHX"}


@pytest.fixture(scope="module")
def con():
    return connect(DATA)


def editable_orders():
    """A fresh database whose orders_receipts table a test may change."""
    db = connect(DATA)
    db.execute("CREATE TABLE copy AS FROM orders_receipts")
    db.execute("DROP VIEW orders_receipts")
    db.execute("ALTER TABLE copy RENAME TO orders_receipts")
    return db


@pytest.mark.parametrize("case", GOLDEN, ids=lambda c: f"{c['sku_id']}-{c['dc']}")
def test_northfield_golden_numbers(con, case):
    key = {"sku_id": case["sku_id"], "dc": case["dc"]}
    cover = call(con, "projected_cover", key)
    assert cover.inventory_position_units == case["position"]
    assert cover.shelf_days == pytest.approx(case["shelf_days"], abs=1e-4)
    assert cover.first_arrival_days == pytest.approx(case["first_arrival_days"], abs=1e-4)
    assert cover.chance_of_lasting == pytest.approx(case["chance_of_lasting"], abs=1e-6)
    share = call(con, "lead_time", key).received_share
    assert share == pytest.approx(case["received_share"], abs=1e-6)

    observed = lead_times(con, *key.values(), AS_OF).observed_days
    waits = {
        o.po_id: sorted(remaining_waits(observed, o.days_waited).tolist())
        for o in open_orders(con, *key.values(), AS_OF)
    }
    assert waits == case["remaining_waits"]
    for order in cover.orders:
        want = case["remaining_waits"][order.po_id]
        assert order.similar_deliveries == len(want)
        assert order.expected_wait_days == (pytest.approx(sum(want) / len(want)) if want else None)


def test_a_case_you_can_check_by_hand():
    # Past orders took 10, 12, 14 and 16 days.
    # Order A has waited 11 days: 1, 3 or 5 more. Order B has waited 13 days: 1 or 3 more.
    # Both take more than 1 day: 2/3 * 1/2 = 1/3, so 2/3 of the time something lands on day 1.
    # Order B is certain to land by day 3, so the remaining 1/3 lands on day 3.
    past = [10, 12, 14, 16]
    arrivals = first_arrival([remaining_waits(past, 11), remaining_waits(past, 13)])
    assert arrivals == [(1, pytest.approx(2 / 3)), (3, pytest.approx(1 / 3))]
    # 300 units, 100 a day: almost sure to last 1 day, an even chance of lasting 3.
    assert chance_of_lasting_until(arrivals, 300, 100, 10) == pytest.approx(5 / 6)


def test_an_order_older_than_any_past_delivery_has_no_forecast():
    db = editable_orders()
    old = "PO-CH-014-BHX-030"
    before = call(db, "projected_cover", WRAPPERS)
    db.execute(
        "UPDATE orders_receipts SET order_date = '2025-01-06' WHERE po_id = $po", {"po": old}
    )
    after = call(db, "projected_cover", WRAPPERS)
    order = next(o for o in after.orders if o.po_id == old)
    assert (order.similar_deliveries, order.expected_wait_days) == (0, None)
    assert after.first_arrival_days > before.first_arrival_days  # the others still count

    db.execute("UPDATE orders_receipts SET order_date = '2025-01-06' WHERE receipt_date IS NULL")
    nothing = call(db, "projected_cover", WRAPPERS)
    assert (nothing.first_arrival_days, nothing.chance_of_lasting) == (None, None)
    assert nothing.status == "no forecast"

    db.execute("DELETE FROM orders_receipts WHERE receipt_date IS NULL")
    assert call(db, "projected_cover", WRAPPERS).status == "nothing on order"


def test_an_empty_shelf_has_no_chance_of_lasting(con):
    empty = call(con, "projected_cover", {"sku_id": "NF-AM-013", "dc": "RTM"})
    assert (empty.on_hand_units, empty.chance_of_lasting, empty.status) == (0, 0, "at risk")


def test_extra_days_delays_the_first_arrival_by_that_much(con):
    now = call(con, "projected_cover", WRAPPERS)
    later = call(con, "projected_cover", WRAPPERS | {"extra_days": 2.5})
    assert later.first_arrival_days == pytest.approx(now.first_arrival_days + 2.5)
    assert later.chance_of_lasting < now.chance_of_lasting
    for before, after in zip(now.orders, later.orders, strict=True):
        assert after.expected_wait_days == pytest.approx(before.expected_wait_days + 2.5)


def test_a_chosen_service_level_replaces_the_class_target(con):
    default = call(con, "safety_stock", WRAPPERS)
    higher = call(con, "safety_stock", WRAPPERS | {"service_level": 0.99})
    assert (default.item_class, default.service_level) == ("BY", 0.95)
    assert higher.service_level == 0.99
    assert higher.reorder_point_units > default.reorder_point_units
    assert higher.todays_reorder_point_units == default.todays_reorder_point_units


@pytest.mark.parametrize(
    "name, arguments, message",
    [
        ("projected_cover", {"sku_id": "NF-CH-014", "dc": "XXX"}, "It is stocked at ANR, BHX"),
        ("lead_time", {"sku_id": "NOPE", "dc": "BHX"}, "Pick a sku_id"),
        ("safety_stock", {"sku_id": "NF-SE-001", "dc": "ANR"}, "seasonal item"),
        ("projected_cover", {"sku_id": "NF-SE-001", "dc": "ANR"}, "seasonal item"),
        ("projected_cover", WRAPPERS | {"extra_days": -1}, "extra_days: "),
        ("safety_stock", WRAPPERS | {"service_level": 1}, "service_level: "),
        ("lead_time", WRAPPERS | {"colour": "red"}, "colour: "),
        ("lead_time", '{"sku_id": ', "arguments: Invalid JSON"),
        ("order_more", WRAPPERS, "Choose one of"),
    ],
)
def test_mistakes_get_a_readable_one_line_error(con, name, arguments, message):
    with pytest.raises(ValueError, match=message) as error:
        call(con, name, arguments)
    assert "\n" not in str(error.value)


def test_command_line_prints_json_or_one_line(capsys):
    main(["lead_time", json.dumps(WRAPPERS)])
    assert json.loads(capsys.readouterr().out)["sku_id"] == "NF-CH-014"
    with pytest.raises(SystemExit) as exit_info:
        main(["lead_time", "{}"])
    assert "sku_id: Field required" in exit_info.value.code  # a message here means exit status 1


def test_described_schemas_match_what_call_accepts(con):
    assert [tool["name"] for tool in describe()] == list(TOOLS)
    for tool in describe():
        schema = tool["input_schema"]
        assert tool["description"]
        assert schema["additionalProperties"] is False
        # The required fields alone are enough, and leaving any of them out is refused.
        required = {name: WRAPPERS[name] for name in schema["required"]}
        call(con, tool["name"], required)
        for name in required:
            with pytest.raises(ValueError, match=name):
                call(con, tool["name"], {k: v for k, v in required.items() if k != name})
        # Every optional field can be sent with its documented default.
        for name, field in schema["properties"].items():
            if "default" in field:
                call(con, tool["name"], required | {name: field["default"]})


def test_the_backtest_never_reads_a_future_receipt():
    sunday = date(2026, 6, 28)
    db = editable_orders()
    before = {c.po_id: c.estimated_days for c in backtest(db, [sunday])}
    assert any(estimate is not None for estimate in before.values())

    # Everything received after that Sunday now arrives 30 days later still.
    db.execute(
        "UPDATE orders_receipts SET receipt_date = receipt_date + 30 WHERE receipt_date > $day",
        {"day": sunday},
    )
    assert {c.po_id: c.estimated_days for c in backtest(db, [sunday])} == before

    # A receipt already known that night does count.
    db.execute(
        "UPDATE orders_receipts SET order_date = order_date - 30 WHERE receipt_date <= $day",
        {"day": sunday},
    )
    assert {c.po_id: c.estimated_days for c in backtest(db, [sunday])} != before


def test_today_comes_from_the_data(con):
    """Move the whole dataset four weeks later and every answer stays the same."""
    db = connect(DATA)
    for table, dates in {
        "orders_receipts": ["order_date", "promised_date", "receipt_date"],
        "inventory_snapshots": ["week_start"],
        "outbound_issues": ["week_start"],
    }.items():
        moved = ", ".join(f"{d} + 28 AS {d}" for d in dates)
        db.execute(f"CREATE TABLE copy AS SELECT * REPLACE ({moved}) FROM {table}")
        db.execute(f"DROP VIEW {table}")
        db.execute(f"ALTER TABLE copy RENAME TO {table}")
    assert call(db, "projected_cover", WRAPPERS) == call(con, "projected_cover", WRAPPERS)


def test_a_notice_saved_by_excel_is_read_or_refused_clearly(tmp_path):
    text = NOTICES.read_text(encoding="utf-8")
    path = tmp_path / "port_notices.csv"
    path.write_text(text, encoding="utf-8-sig")
    assert read_notices(path) == read_notices()
    path.write_text(text.replace("2026-12-11", "11/12/2026"), encoding="utf-8")
    with pytest.raises(ValueError, match="port_notices.csv line 2, as_of: "):
        read_notices(path)


def test_every_port_notice_names_its_source_and_a_real_dc(con):
    dcs = {row[0] for row in con.execute("SELECT DISTINCT dest FROM orders_receipts").fetchall()}
    notices = read_notices()
    assert notices
    for notice in notices:
        assert notice.dc in dcs
        assert notice.url.scheme == "https"
        with pytest.raises(ValueError, match="max_days must not be below min_days"):
            PortNotice.model_validate(notice.model_dump() | {"min_days": notice.max_days + 1})
