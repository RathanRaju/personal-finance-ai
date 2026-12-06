"""Unsupervised anomaly scores with an Isolation Forest.

A starting point to compare with the rules in `fct_anomaly_flags`. Every feature
only looks *backwards* (expanding windows shifted by one), so a transaction is
scored on what was known before it happened.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

FEATURES = [
    "log_amount", "amount_z_in_category", "amount_vs_merchant", "is_new_merchant",
    "is_night", "minutes_since_identical", "is_card",
]


def build_features(txns: pd.DataFrame) -> pd.DataFrame:
    df = txns[txns["direction"] == "out"].copy()
    df["transaction_ts"] = pd.to_datetime(df["transaction_ts"])
    df["abs_amount"] = df["abs_amount"].astype(float)
    df = df.sort_values(["account_id", "transaction_ts", "transaction_id"])

    by_cat = df.groupby(["account_id", "category"])["abs_amount"]
    mean = by_cat.transform(lambda s: s.expanding().mean().shift(1))
    std = by_cat.transform(lambda s: s.expanding().std().shift(1))
    by_merchant = df.groupby(["account_id", "merchant_name"])["abs_amount"]
    merchant_median = by_merchant.transform(lambda s: s.expanding().median().shift(1))

    df["log_amount"] = np.log1p(df["abs_amount"])
    df["amount_z_in_category"] = ((df["abs_amount"] - mean) / std.replace(0, np.nan)).fillna(0).clip(-5, 20)
    df["amount_vs_merchant"] = (df["abs_amount"] / merchant_median).fillna(1).clip(0, 50)
    df["is_new_merchant"] = (df.groupby(["account_id", "merchant_name"]).cumcount() == 0).astype(int)
    df["is_night"] = (df["transaction_ts"].dt.hour < 5).astype(int)
    previous = df.groupby(["account_id", "merchant_key", "abs_amount"])["transaction_ts"].shift(1)
    minutes = (df["transaction_ts"] - previous).dt.total_seconds() / 60
    df["minutes_since_identical"] = np.log1p(minutes.fillna(10**6).clip(0, 10**6))
    df["is_card"] = (df["transaction_type"] == "CARD_PAYMENT").astype(int)
    return df


def score_transactions(txns: pd.DataFrame, seed: int = 42) -> pd.DataFrame:
    """Return transaction_id + ml_score (higher = more unusual)."""
    df = build_features(txns)
    model = IsolationForest(n_estimators=300, contamination="auto", random_state=seed)
    model.fit(df[FEATURES])
    df["ml_score"] = -model.score_samples(df[FEATURES])
    return df[["transaction_id", "ml_score"]].reset_index(drop=True)
