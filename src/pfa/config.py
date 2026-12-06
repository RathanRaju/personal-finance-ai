"""Paths and settings, read from environment variables (and a local .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(os.getenv("PFA_HOME", Path(__file__).resolve().parents[2]))
load_dotenv(REPO_ROOT / ".env")

DATA_DIR = REPO_ROOT / "data" / "synthetic"
WAREHOUSE_DIR = REPO_ROOT / "warehouse"
SNAPSHOT_DIR = REPO_ROOT / "app" / "demo_data"
REPORTS_DIR = REPO_ROOT / "reports"
DBT_DIR = REPO_ROOT / "dbt"
LLM_CACHE_SEED = DBT_DIR / "seeds" / "merchant_llm_cache.csv"

# Dataset (BigQuery) / schema (DuckDB) names. dbt builds "pfa_<layer>" from target schema "pfa".
RAW_DATASET = "pfa_raw"
EVAL_DATASET = "pfa_eval"
MARTS_DATASET = "pfa_marts"
ML_DATASET = "pfa_ml"


class SetupError(RuntimeError):
    """A configuration problem the user can fix (shown as a one-line message, no traceback)."""


@dataclass(frozen=True)
class Settings:
    backend: str
    duckdb_path: Path
    gcp_project: str | None
    bq_location: str
    gcs_bucket: str | None
    max_bytes_billed: int
    gemini_api_key: str | None
    gemini_model: str


def get_settings() -> Settings:
    duckdb_path = Path(os.getenv("PFA_DUCKDB_PATH", WAREHOUSE_DIR / "finance.duckdb"))
    backend = os.getenv("PFA_BACKEND", "").strip().lower()
    if not backend:
        backend = "duckdb" if duckdb_path.exists() else "snapshot"
    return Settings(
        backend=backend,
        duckdb_path=duckdb_path,
        gcp_project=os.getenv("GCP_PROJECT_ID") or None,
        bq_location=os.getenv("BQ_LOCATION", "europe-west2"),
        # Set to land raw files in Cloud Storage before BigQuery loads them (needs billing,
        # e.g. the free trial). Empty = load files straight into BigQuery (sandbox-friendly).
        gcs_bucket=os.getenv("GCS_BUCKET", "").strip() or None,
        # Hard cap per query. 1 GB is far more than this project needs and keeps every
        # query comfortably inside the free 1 TB/month.
        max_bytes_billed=int(os.getenv("BQ_MAX_BYTES_BILLED", str(1_000_000_000))),
        gemini_api_key=os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or None,
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
    )
