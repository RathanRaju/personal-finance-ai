"""Load the generated CSVs into the warehouse.

Targets:

* ``duckdb``   a local file (``warehouse/finance.duckdb``) - zero setup, zero cost
* ``bigquery`` Google BigQuery, using *load jobs* (allowed even in the no-card sandbox,
               which blocks DML such as INSERT/MERGE but not loads). When GCS_BUCKET is
               set, files land in a Cloud Storage bucket first and BigQuery loads from
               there - the usual lake-then-warehouse pattern (needs billing, e.g. the
               free trial).

Every load is a full replace (``WRITE_TRUNCATE``), so re-running is always safe.
The label files go to a separate ``pfa_eval`` dataset that dbt never reads, which
keeps the ground truth away from the models by construction.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from ..config import DATA_DIR, EVAL_DATASET, RAW_DATASET, SetupError, get_settings

# Column name -> BigQuery type. DuckDB types are mapped from these.
SCHEMAS: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "accounts": (RAW_DATASET, [
        ("account_id", "STRING"), ("persona_id", "STRING"), ("owner_name", "STRING"),
        ("profile", "STRING"), ("account_type", "STRING"), ("currency", "STRING"),
        ("opening_balance", "NUMERIC"), ("opening_date", "DATE"),
    ]),
    "transactions": (RAW_DATASET, [
        ("transaction_id", "STRING"), ("account_id", "STRING"), ("transaction_ts", "DATETIME"),
        ("description", "STRING"), ("amount", "NUMERIC"), ("currency", "STRING"),
        ("transaction_type", "STRING"), ("balance_after", "NUMERIC"),
    ]),
    "labels_categories": (EVAL_DATASET, [
        ("transaction_id", "STRING"), ("true_merchant", "STRING"), ("true_category", "STRING"),
    ]),
    "labels_anomalies": (EVAL_DATASET, [
        ("transaction_id", "STRING"), ("account_id", "STRING"), ("anomaly_type", "STRING"),
        ("note", "STRING"),
    ]),
}

_DUCKDB_TYPES = {"STRING": "VARCHAR", "NUMERIC": "DECIMAL(12,2)", "DATETIME": "TIMESTAMP",
                 "DATE": "DATE"}


def _csv_path(data_dir: Path, table: str) -> Path:
    path = data_dir / f"{table}.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} not found - run `pfa generate` first.")
    return path


def load_duckdb(data_dir: Path = DATA_DIR, db_path: Path | None = None) -> dict[str, int]:
    import duckdb

    db_path = db_path or get_settings().duckdb_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    with duckdb.connect(str(db_path)) as con:
        for table, (dataset, columns) in SCHEMAS.items():
            path = _csv_path(data_dir, table)
            col_spec = ", ".join(f"'{name}': '{_DUCKDB_TYPES[typ]}'" for name, typ in columns)
            con.execute(f"create schema if not exists {dataset}")
            con.execute(
                f"create or replace table {dataset}.{table} as "
                f"select * from read_csv(?, header = true, columns = {{{col_spec}}})",
                [str(path)],
            )
            counts[f"{dataset}.{table}"] = con.execute(
                f"select count(*) from {dataset}.{table}").fetchone()[0]
    return counts


# --------------------------------------------------------------------- Cloud Storage
# Raw files land in a bucket first, laid out like a typical data lake:
#   gs://<bucket>/raw/source=synthetic/load_date=YYYY-MM-DD/transactions.csv
#   gs://<bucket>/eval/source=synthetic/load_date=YYYY-MM-DD/labels_anomalies.csv
# BigQuery then loads from those URIs. Each run gets its own dated folder, so the
# landing zone keeps a history of exactly what was loaded; a lifecycle rule deletes
# files after LANDING_RETENTION_DAYS to keep storage tiny.

LANDING_RETENTION_DAYS = 30


def landing_path(table: str, load_date: date) -> str:
    zone = "eval" if SCHEMAS[table][0] == EVAL_DATASET else "raw"
    return f"{zone}/source=synthetic/load_date={load_date.isoformat()}/{table}.csv"


def ensure_bucket(storage_client, name: str, location: str):
    """Return the bucket, creating it (private, uniform access, auto-expiry) if needed."""
    from google.api_core import exceptions

    bucket = storage_client.bucket(name)
    try:
        if bucket.exists():
            return bucket
    except exceptions.BadRequest as exc:
        raise SetupError(f"'{name}' is not a valid bucket name: use 3-63 lowercase letters, "
                         "numbers and dashes, e.g. YOUR_PROJECT_ID-pfa-landing.") from exc
    except exceptions.Forbidden as exc:
        raise SetupError(
            f"The bucket name '{name}' belongs to someone else (bucket names are global). "
            "Pick another GCS_BUCKET, e.g. YOUR_PROJECT_ID-pfa-landing.") from exc
    bucket.iam_configuration.uniform_bucket_level_access_enabled = True
    bucket.iam_configuration.public_access_prevention = "enforced"
    bucket.add_lifecycle_delete_rule(age=LANDING_RETENTION_DAYS)
    try:
        return storage_client.create_bucket(bucket, location=location)
    except (exceptions.Forbidden, exceptions.BadRequest) as exc:
        raise SetupError(
            "Could not create the Cloud Storage bucket. Cloud Storage needs billing on the "
            "project (the free trial counts) - the BigQuery sandbox alone doesn't include it. "
            f"Leave GCS_BUCKET empty to load straight into BigQuery instead.\nDetails: {exc}"
        ) from exc


def upload_to_gcs(data_dir: Path, bucket_name: str, project: str, location: str,
                  load_date: date | None = None) -> dict[str, str]:
    """Upload every CSV to the landing zone and return {table: gs:// URI}."""
    from google.cloud import storage

    load_date = load_date or date.today()
    client = storage.Client(project=project)
    bucket = ensure_bucket(client, bucket_name, location)
    uris: dict[str, str] = {}
    for table in SCHEMAS:
        blob = bucket.blob(landing_path(table, load_date))
        blob.upload_from_filename(str(_csv_path(data_dir, table)), content_type="text/csv")
        uris[table] = f"gs://{bucket_name}/{blob.name}"
    return uris


# -------------------------------------------------------------------------- BigQuery
_BUCKET_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{1,61}[a-z0-9]$")


def check_gcp_settings(project: str | None, bucket: str | None) -> None:
    """Fail fast, in plain English, on the usual .env mistakes."""
    if not project:
        raise SetupError("GCP_PROJECT_ID is empty in .env - add your Google Cloud project id.")
    for name, value in (("GCP_PROJECT_ID", project), ("GCS_BUCKET", bucket)):
        if value and "YOUR_PROJECT_ID" in value.upper():
            raise SetupError(f"{name} in .env still contains the placeholder YOUR_PROJECT_ID - "
                             "replace it with your real project id (e.g. pfa-project-123456).")
    if bucket and not _BUCKET_NAME.match(bucket):
        raise SetupError(f"GCS_BUCKET '{bucket}' is not a valid bucket name: use 3-63 lowercase "
                         "letters, numbers and dashes.")


def load_bigquery(data_dir: Path = DATA_DIR, project: str | None = None,
                  location: str | None = None, bucket: str | None = None) -> dict[str, int]:
    """Load the CSVs into BigQuery: via Cloud Storage when a bucket is set, else directly."""
    from google.cloud import bigquery

    settings = get_settings()
    project = project or settings.gcp_project
    location = location or settings.bq_location
    bucket = bucket or settings.gcs_bucket
    check_gcp_settings(project, bucket)

    uris: dict[str, str] = {}
    if bucket:
        uris = upload_to_gcs(data_dir, bucket, project, location)
        print(f"  landed {len(uris)} files in gs://{bucket}/ (raw/ and eval/ zones)")
    else:
        print("  GCS_BUCKET not set - loading files straight into BigQuery")

    client = bigquery.Client(project=project, location=location)
    counts: dict[str, int] = {}
    for dataset_name in {dataset for dataset, _ in SCHEMAS.values()}:
        dataset = bigquery.Dataset(f"{project}.{dataset_name}")
        dataset.location = location
        client.create_dataset(dataset, exists_ok=True)

    for table, (dataset_name, columns) in SCHEMAS.items():
        table_id = f"{project}.{dataset_name}.{table}"
        job_config = bigquery.LoadJobConfig(
            schema=[bigquery.SchemaField(name, typ) for name, typ in columns],
            source_format=bigquery.SourceFormat.CSV,
            skip_leading_rows=1,
            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        )
        if table in uris:
            client.load_table_from_uri(uris[table], table_id, job_config=job_config).result()
        else:
            with _csv_path(data_dir, table).open("rb") as handle:
                client.load_table_from_file(handle, table_id, job_config=job_config).result()
        counts[table_id] = client.get_table(table_id).num_rows
    return counts
