from datetime import timedelta

import pytest

from shared.data.generate_northfield import (
    DATA_DIR,
    REPO,
    START,
    WEEK_TABLES,
    WEEKS,
    build,
    to_frame,
)
from shared.schemas.northfield import TABLES
from shared.utils.loaders import connect


@pytest.fixture(scope="module")
def con():
    return connect()


def test_generator_reproduces_the_committed_files():
    for name, rows in build().items():
        committed = (DATA_DIR / f"{name}.csv").read_text(encoding="utf-8")
        assert to_frame(name, rows).to_csv(index=False, lineterminator="\n") == committed, name


def test_parquet_and_csv_hold_the_same_rows(con):
    for name in TABLES:
        csv = f"read_csv('{DATA_DIR / name}.csv')"
        for left, right in [(name, csv), (csv, name)]:
            sql = f"SELECT count(*) FROM (FROM {left} EXCEPT ALL FROM {right})"
            assert con.execute(sql).fetchone()[0] == 0, name


def test_every_week_folder_holds_an_exact_copy_of_its_tables():
    weeks = {str(p.relative_to(REPO)) for p in REPO.glob("month-*/w*") if p.is_dir()}
    assert weeks == set(WEEK_TABLES)
    for week, names in WEEK_TABLES.items():
        copies = {p.name: p.read_bytes() for p in (REPO / week / "data").iterdir()}
        assert copies == {f"{n}.csv": (DATA_DIR / f"{n}.csv").read_bytes() for n in names}, week


def test_stock_reconciles_every_week(con):
    """Closing stock moves only by what was received and what was shipped."""
    checked, broken = con.execute(
        """
        WITH receipts AS (
            SELECT sku_id, dest AS location_id,
                   $start + 7 * ((receipt_date - $start) // 7)::INT AS week_start,
                   sum(qty_received) AS received
            FROM orders_receipts WHERE receipt_date IS NOT NULL GROUP BY ALL
        ), moves AS (
            SELECT on_hand - lag(on_hand) OVER (
                       PARTITION BY sku_id, location_id ORDER BY week_start) AS change,
                   coalesce(received, 0) - units_shipped AS expected
            FROM inventory_snapshots
            JOIN outbound_issues USING (sku_id, location_id, week_start)
            LEFT JOIN receipts USING (sku_id, location_id, week_start)
        )
        SELECT count(change), count(*) FILTER (change <> expected) FROM moves
        """,
        {"start": START},
    ).fetchone()
    assert checked == 120 * (WEEKS - 1)
    assert broken == 0


def test_every_order_points_at_a_known_sku_and_dc(con):
    orphans = con.execute(
        """
        SELECT count(*) FROM orders_receipts o
        LEFT JOIN sku_master s USING (sku_id)
        LEFT JOIN locations l ON l.location_id = o.dest AND l.type = 'DC'
        WHERE s.sku_id IS NULL OR l.location_id IS NULL
        """
    ).fetchone()[0]
    assert orphans == 0


def test_history_covers_the_stated_weeks(con):
    first, last, weeks = con.execute(
        "SELECT min(week_start), max(week_start), count(DISTINCT week_start) FROM outbound_issues"
    ).fetchone()
    assert (first, last, weeks) == (START, START + timedelta(7 * (WEEKS - 1)), WEEKS)
