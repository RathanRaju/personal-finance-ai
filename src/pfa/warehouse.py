"""One small interface over the three places the marts can live.

* ``duckdb``    the local file built by `pfa pipeline` / `dbt build --target local`
* ``bigquery``  your BigQuery sandbox (needs GCP_PROJECT_ID and `gcloud auth application-default login`)
* ``snapshot``  Parquet files in app/demo_data, so the hosted demo needs no warehouse at all

Python code reads small, per-account slices into pandas and does the rest there, so
the only SQL that must work on both engines lives in dbt (and in the text-to-SQL
feature, which asks Gemini for the right dialect).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

import pandas as pd

from .config import MARTS_DATASET, SNAPSHOT_DIR, get_settings

MART_TABLES = (
    "dim_account", "dim_category", "dim_date", "dim_merchant", "fct_transactions",
    "fct_daily_balance", "fct_weekly_spend", "fct_monthly_spend", "fct_recurring_payments",
    "fct_anomaly_flags",
)
_SAFE_VALUE = re.compile(r"^[A-Za-z0-9_\-]+$")


class Warehouse(Protocol):
    dialect: str  # "duckdb" or "bigquery" - also the sqlglot dialect name

    def qualify(self, table: str, dataset: str = MARTS_DATASET) -> str: ...
    def query(self, sql: str) -> pd.DataFrame: ...


def read_table(wh: Warehouse, table: str, account_id: str | None = None,
               dataset: str = MARTS_DATASET) -> pd.DataFrame:
    """Read a whole mart table, optionally for one account only."""
    sql = f"select * from {wh.qualify(table, dataset)}"
    if account_id is not None:
        if not _SAFE_VALUE.match(account_id):
            raise ValueError(f"Unexpected account id: {account_id!r}")
        sql += f" where account_id = '{account_id}'"
    return wh.query(sql)


class DuckDBWarehouse:
    dialect = "duckdb"

    def __init__(self, path: Path | None = None, read_only: bool = True):
        import duckdb

        self.path = path
        self.con = duckdb.connect(str(path) if path else ":memory:", read_only=read_only and bool(path))

    def qualify(self, table: str, dataset: str = MARTS_DATASET) -> str:
        return f"{dataset}.{table}"

    def query(self, sql: str) -> pd.DataFrame:
        return self.con.execute(sql).df()


class SnapshotWarehouse(DuckDBWarehouse):
    """DuckDB in memory, with a view over each Parquet file in the snapshot folder."""

    def __init__(self, folder: Path = SNAPSHOT_DIR):
        super().__init__(None, read_only=False)
        files = sorted(folder.glob("*.parquet"))
        if not files:
            raise FileNotFoundError(f"No snapshot in {folder} - run `pfa pipeline` first.")
        self.con.execute(f"create schema if not exists {MARTS_DATASET}")
        for file in files:
            # Views can't take bound parameters, so quote the path as a SQL literal.
            path = file.resolve().as_posix().replace("'", "''")
            self.con.execute(
                f"create view {MARTS_DATASET}.{file.stem} as select * from read_parquet('{path}')")


class BigQueryWarehouse:
    dialect = "bigquery"

    def __init__(self, project: str, location: str, max_bytes_billed: int):
        from google.cloud import bigquery

        self._bq = bigquery
        self.project = project
        self.max_bytes_billed = max_bytes_billed
        self.client = bigquery.Client(project=project, location=location)

    def qualify(self, table: str, dataset: str = MARTS_DATASET) -> str:
        return f"`{self.project}.{dataset}.{table}`"

    def dry_run_bytes(self, sql: str) -> int:
        config = self._bq.QueryJobConfig(dry_run=True, use_query_cache=False)
        return int(self.client.query(sql, job_config=config).total_bytes_processed or 0)

    def query(self, sql: str) -> pd.DataFrame:
        config = self._bq.QueryJobConfig(maximum_bytes_billed=self.max_bytes_billed)
        return self.client.query(sql, job_config=config).to_dataframe()


def get_warehouse(backend: str | None = None) -> Warehouse:
    settings = get_settings()
    backend = (backend or settings.backend).lower()
    if backend == "bigquery":
        if not settings.gcp_project:
            raise ValueError("PFA_BACKEND=bigquery needs GCP_PROJECT_ID in .env")
        return BigQueryWarehouse(settings.gcp_project, settings.bq_location,
                                 settings.max_bytes_billed)
    if backend == "duckdb":
        if not settings.duckdb_path.exists():
            raise FileNotFoundError(
                f"{settings.duckdb_path} not found - run `uv run pfa pipeline` first.")
        return DuckDBWarehouse(settings.duckdb_path)
    if backend == "snapshot":
        return SnapshotWarehouse()
    raise ValueError(f"Unknown backend {backend!r} (use duckdb, bigquery or snapshot)")


def export_snapshot(folder: Path = SNAPSHOT_DIR) -> list[Path]:
    """Copy every mart from the local DuckDB file to Parquet for the hosted demo."""
    wh = get_warehouse("duckdb")
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for table in MART_TABLES:
        path = folder / f"{table}.parquet"
        read_table(wh, table).to_parquet(path, index=False)
        written.append(path)
    return written
