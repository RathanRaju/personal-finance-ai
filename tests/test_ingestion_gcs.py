"""BigQuery loading, with and without the Cloud Storage landing zone - using fakes,
so no Google account or network is needed."""

from __future__ import annotations

from datetime import date

import pytest

from pfa.data_gen import generate, write
from pfa.ingestion import load as load_module

LOAD_DATE = date(2026, 12, 6)


class FakeBlob:
    def __init__(self, name: str, store: dict):
        self.name, self.store = name, store

    def upload_from_filename(self, filename: str, content_type: str | None = None):
        self.store[self.name] = filename


class FakeIAM:
    uniform_bucket_level_access_enabled = False
    public_access_prevention = "inherited"


class FakeBucket:
    def __init__(self, name: str, exists: bool, store: dict):
        self.name, self._exists, self.store = name, exists, store
        self.iam_configuration = FakeIAM()
        self.lifecycle_age = None

    def exists(self):
        return self._exists

    def add_lifecycle_delete_rule(self, age: int):
        self.lifecycle_age = age

    def blob(self, name: str):
        return FakeBlob(name, self.store)


class FakeStorageClient:
    instances: list[FakeStorageClient] = []

    def __init__(self, project=None, bucket_exists=False):
        self.project, self.bucket_exists = project, bucket_exists
        self.uploads: dict[str, str] = {}
        self.created: list[tuple[FakeBucket, str]] = []
        FakeStorageClient.instances.append(self)

    def bucket(self, name: str):
        return FakeBucket(name, self.bucket_exists, self.uploads)

    def create_bucket(self, bucket, location=None):
        self.created.append((bucket, location))
        return bucket


class FakeJob:
    def result(self):
        return self


class FakeTable:
    num_rows = 42


class FakeBigQueryClient:
    instances: list[FakeBigQueryClient] = []

    def __init__(self, project=None, location=None):
        self.project, self.location = project, location
        self.from_uri: dict[str, str] = {}
        self.from_file: list[str] = []
        FakeBigQueryClient.instances.append(self)

    def create_dataset(self, dataset, exists_ok=False):
        pass

    def load_table_from_uri(self, uri, table_id, job_config=None):
        self.from_uri[table_id] = uri
        return FakeJob()

    def load_table_from_file(self, handle, table_id, job_config=None):
        self.from_file.append(table_id)
        return FakeJob()

    def get_table(self, table_id):
        return FakeTable()


@pytest.fixture
def data_dir(tmp_path):
    tables = generate(seed=1, end=date(2026, 3, 31), months=3)
    return write(tables, tmp_path, 1, date(2026, 3, 31), 3)


@pytest.fixture
def fakes(monkeypatch):
    from google.cloud import bigquery, storage

    FakeStorageClient.instances.clear()
    FakeBigQueryClient.instances.clear()
    monkeypatch.setattr(storage, "Client", FakeStorageClient)
    monkeypatch.setattr(bigquery, "Client", FakeBigQueryClient)
    monkeypatch.setattr(load_module, "date", type("D", (), {"today": staticmethod(lambda: LOAD_DATE)}))


def test_landing_paths_split_raw_and_eval():
    assert load_module.landing_path("transactions", LOAD_DATE) == \
        "raw/source=synthetic/load_date=2026-12-06/transactions.csv"
    assert load_module.landing_path("labels_anomalies", LOAD_DATE).startswith("eval/")


def test_loads_via_cloud_storage_when_bucket_set(data_dir, fakes):
    counts = load_module.load_bigquery(data_dir, project="proj", location="europe-west2",
                                       bucket="proj-pfa-landing")
    storage_client = FakeStorageClient.instances[0]
    bq = FakeBigQueryClient.instances[0]

    # Every file uploaded under a dated folder, and BigQuery loaded each one from its URI.
    assert len(storage_client.uploads) == len(load_module.SCHEMAS)
    assert bq.from_file == []
    assert bq.from_uri["proj.pfa_raw.transactions"] == (
        "gs://proj-pfa-landing/raw/source=synthetic/load_date=2026-12-06/transactions.csv")
    assert bq.from_uri["proj.pfa_eval.labels_anomalies"].startswith("gs://proj-pfa-landing/eval/")
    assert len(counts) == len(load_module.SCHEMAS)


def test_new_bucket_is_private_regional_and_expires_files(data_dir, fakes):
    load_module.load_bigquery(data_dir, project="proj", location="europe-west2",
                             bucket="proj-pfa-landing")
    bucket, location = FakeStorageClient.instances[0].created[0]
    assert location == "europe-west2"
    assert bucket.iam_configuration.uniform_bucket_level_access_enabled is True
    assert bucket.iam_configuration.public_access_prevention == "enforced"
    assert bucket.lifecycle_age == load_module.LANDING_RETENTION_DAYS


def test_loads_directly_without_bucket(data_dir, fakes, monkeypatch):
    monkeypatch.delenv("GCS_BUCKET", raising=False)
    load_module.load_bigquery(data_dir, project="proj", location="europe-west2")
    bq = FakeBigQueryClient.instances[0]
    assert FakeStorageClient.instances == []
    assert bq.from_uri == {} and len(bq.from_file) == len(load_module.SCHEMAS)


@pytest.mark.parametrize("project,bucket,message", [
    (None, None, "GCP_PROJECT_ID is empty"),
    ("YOUR_PROJECT_ID", None, "placeholder"),
    ("pfa-123", "YOUR_PROJECT_ID-pfa-landing", "placeholder"),
    ("pfa-123", "Pfa_Landing!", "not a valid bucket name"),
])
def test_settings_mistakes_get_plain_messages(project, bucket, message):
    from pfa.config import SetupError

    with pytest.raises(SetupError, match=message):
        load_module.check_gcp_settings(project, bucket)


def test_cli_prints_setup_problem_without_traceback(monkeypatch, capsys):
    from pfa import cli

    monkeypatch.setenv("GCP_PROJECT_ID", "YOUR_PROJECT_ID")
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["load", "--target", "bigquery"])
    assert "Setup problem" in str(exit_info.value) and "placeholder" in str(exit_info.value)
