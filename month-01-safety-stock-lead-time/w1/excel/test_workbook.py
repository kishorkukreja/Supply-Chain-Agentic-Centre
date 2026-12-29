"""Check the numbers saved in safety-stock.xlsx against golden.json and the Python solver.

The workbook does its own arithmetic from its own copy of the data, so this is a real comparison.
If you changed a yellow cell and saved, these tests fail. `git checkout` brings the file back.
"""

import json
from pathlib import Path

import pytest
from build_workbook import OUTPUT, build
from classify import classify
from history import demand, lead_times
from openpyxl import load_workbook
from safety_stock import (
    buffer_from_distribution,
    buffer_from_mean_and_std,
    buffer_from_promise,
    service_from_reorder_point,
)

from shared.data.generate_northfield import AS_OF
from shared.utils.loaders import connect

W1 = Path(__file__).parent.parent
GOLDEN = {(c["sku_id"], c["dc"]): c for c in json.loads((W1 / "golden.json").read_text())}


@pytest.fixture(scope="module")
def saved():
    return load_workbook(OUTPUT, data_only=True)


@pytest.fixture(scope="module")
def con():
    return connect(W1 / "data")


def named(wb, name):
    sheet, cell = wb.defined_names[name].attr_text.split("!")
    return wb[sheet.strip("'")][cell.replace("$", "")].value


def test_no_formula_returns_an_error(saved):
    errors = [
        f"{ws.title}!{cell.coordinate}"
        for ws in saved
        for row in ws.iter_rows()
        for cell in row
        if cell.data_type == "e"
    ]
    assert errors == []


def test_calculator_matches_the_golden_numbers_for_wrappers(saved):
    want = GOLDEN["NF-CH-014", "RTM"]
    assert named(saved, "item_class") == want["item_class"]
    assert named(saved, "target") == want["target"]
    assert named(saved, "daily_demand") == pytest.approx(want["mean_daily"], abs=1e-4)
    assert named(saved, "daily_sd") == pytest.approx(want["std_daily"], abs=1e-4)
    assert named(saved, "promised_wait") == want["promised_days"]
    assert named(saved, "receipts") == want["receipts"]
    for here, there in (
        ("today", "today"),
        ("textbook", "mean_and_std"),
        ("search", "distribution"),
    ):
        assert named(saved, f"stock_{here}") == pytest.approx(want[there]["safety_stock"], abs=0.01)
        assert named(saved, f"reorder_{here}") == pytest.approx(
            want[there]["reorder_point"], abs=0.01
        )
        assert named(saved, f"service_{here}") == pytest.approx(
            want[there]["real_service"], abs=1e-4
        )


def test_all_96_items_match_the_python_solver(saved, con):
    items = classify(con)
    rows = [r for r in saved["All items"].iter_rows(min_row=13, values_only=True) if r[0]]
    assert len(rows) == 96
    for row in rows:
        key = row[17], row[18]
        d, waits = demand(con, *key), lead_times(con, *key, AS_OF)
        target = items[key].service_target
        points = [
            buffer_from_promise(*d, waits.promised_days, 0.95),
            buffer_from_promise(*d, waits.observed_days.mean(), target),
            buffer_from_mean_and_std(*d, waits.observed_days, target),
            buffer_from_distribution(*d, waits.observed_days, target),
        ]
        assert (row[1], row[2]) == (items[key].item_class, target), key
        for col, buffer in zip((8, 10, 12, 14), points):
            assert row[col] == pytest.approx(buffer.reorder_point, abs=0.01), (key, col)
        for col, buffer in zip((9, 11, 13), points):
            real = service_from_reorder_point(buffer.reorder_point, *d, waits.observed_days)
            assert row[col] == pytest.approx(real, abs=1e-6), (key, col)


def test_the_saved_workbook_has_the_formulas_the_script_writes():
    def formulas(wb):
        return {
            (ws.title, cell.coordinate): cell.value
            for ws in wb
            for row in ws.iter_rows()
            for cell in row
            if cell.data_type == "f"
        }

    def names(wb):
        return {key: name.attr_text for key, name in wb.defined_names.items()}

    committed, rebuilt = load_workbook(OUTPUT), build()
    assert formulas(committed) == formulas(rebuilt)
    assert names(committed) == names(rebuilt)
