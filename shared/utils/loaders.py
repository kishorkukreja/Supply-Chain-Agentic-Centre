"""Open the Northfield Pantry tables in DuckDB."""

import duckdb

from shared.data.generate_northfield import DATA_DIR
from shared.schemas.northfield import TABLES


def connect() -> duckdb.DuckDBPyConnection:
    """An in-memory database with one view per Northfield table."""
    con = duckdb.connect()
    for name in TABLES:
        path = DATA_DIR / f"{name}.parquet"
        if not path.exists():
            raise FileNotFoundError(
                f"{path} is missing. Run: uv run python -m shared.data.generate_northfield"
            )
        con.read_parquet(str(path)).create_view(name)
    return con
