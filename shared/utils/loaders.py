"""Open a folder of Northfield Pantry tables in DuckDB."""

from pathlib import Path

import duckdb

from shared.data.generate_northfield import DATA_DIR


def connect(folder: Path = DATA_DIR) -> duckdb.DuckDBPyConnection:
    """An in-memory database with one view per table in the folder.

    The shared folder holds Parquet files. Week folders hold CSV files you can open in Excel.
    """
    files = sorted(folder.glob("*.parquet")) or sorted(folder.glob("*.csv"))
    if not files:
        raise FileNotFoundError(
            f"No tables in {folder}. Run: uv run python -m shared.data.generate_northfield"
        )
    con = duckdb.connect()
    for path in files:
        read = con.read_parquet if path.suffix == ".parquet" else con.read_csv
        read(str(path)).create_view(path.stem)
    return con
