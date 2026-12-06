from __future__ import annotations

import pytest

from pfa.config import SNAPSHOT_DIR
from pfa.warehouse import SnapshotWarehouse


@pytest.fixture(scope="session")
def snapshot_wh():
    """The committed Parquet snapshot - lets tests run with no warehouse at all."""
    if not any(SNAPSHOT_DIR.glob("*.parquet")):
        pytest.skip("No snapshot in app/demo_data - run `uv run pfa pipeline` first.")
    return SnapshotWarehouse(SNAPSHOT_DIR)


@pytest.fixture(scope="session")
def account_ids(snapshot_wh):
    from pfa.warehouse import read_table

    return list(read_table(snapshot_wh, "dim_account")["account_id"])
