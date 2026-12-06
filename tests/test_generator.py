from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from pfa.data_gen import generate

END = date(2026, 3, 31)


@pytest.fixture(scope="module")
def tables():
    return generate(seed=7, end=END, months=6)


def test_same_seed_same_data(tables):
    again = generate(seed=7, end=END, months=6)
    for name, df in tables.items():
        pd.testing.assert_frame_equal(df, again[name])


def test_different_seed_different_data(tables):
    other = generate(seed=8, end=END, months=6)
    assert not tables["transactions"]["amount"].equals(other["transactions"]["amount"])


def test_running_balance_reconciles(tables):
    tx = tables["transactions"]
    opening = tables["accounts"].set_index("account_id")["opening_balance"]
    for account_id, g in tx.groupby("account_id", sort=False):
        expected = (opening[account_id] + g["amount"].cumsum()).round(2)
        assert (expected - g["balance_after"]).abs().max() < 0.005


def test_dates_inside_window(tables):
    ts = pd.to_datetime(tables["transactions"]["transaction_ts"])
    assert ts.min() >= pd.Timestamp("2025-10-01")
    assert ts.max() <= pd.Timestamp("2026-03-31 23:59:59")


def test_ids_unique_and_labels_point_at_real_transactions(tables):
    tx_ids = tables["transactions"]["transaction_id"]
    assert tx_ids.is_unique
    assert set(tables["labels_categories"]["transaction_id"]) == set(tx_ids)
    assert set(tables["labels_anomalies"]["transaction_id"]) <= set(tx_ids)


def test_every_account_has_income_and_spending(tables):
    tx = tables["transactions"]
    for _, g in tx.groupby("account_id"):
        assert (g["amount"] > 0).any() and (g["amount"] < 0).any()


def test_all_anomaly_types_injected():
    full = generate()
    kinds = set(full["labels_anomalies"]["anomaly_type"])
    assert kinds == {"duplicate_charge", "recurring_price_change", "new_subscription",
                     "unusual_large_spend", "suspicious_card_spend"}


def test_raw_export_has_no_categories(tables):
    assert "category" not in tables["transactions"].columns
