"""Backtest weekly discretionary-spend forecasts.

Recurring payments (rent, bills, subscriptions) are known in advance, so they are
scheduled rather than forecast; the models predict only the discretionary part.

    engine="local"     simple baselines in pandas - free, offline, always available
    engine="bigquery"  adds TimesFM (AI.FORECAST) and ARIMA_PLUS (BigQuery ML)

Every model is scored on the same hold-out: the last ``horizon`` complete weeks.
A model is only worth having if it beats the baselines.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import ML_DATASET, REPORTS_DIR
from ..warehouse import Warehouse, get_warehouse, read_table

SQL_DIR = Path(__file__).parent / "sql"
TARGET = "discretionary_spend"


def weekly_series(wh: Warehouse) -> pd.DataFrame:
    df = read_table(wh, "fct_weekly_spend")
    df = df[df["is_complete_week"].astype(bool)].copy()
    df["week_start"] = pd.to_datetime(df["week_start"])
    df[TARGET] = df[TARGET].astype(float)
    return df.sort_values(["account_id", "week_start"])


def baseline_forecasts(train: np.ndarray, horizon: int) -> dict[str, np.ndarray]:
    """Simple baselines a 'real' model has to beat."""
    level = train[0]
    for value in train[1:]:
        level = 0.3 * value + 0.7 * level  # simple exponential smoothing
    seasonal = (np.array([train[len(train) - 52 + i] for i in range(horizon)])
                if len(train) >= 52 else np.full(horizon, train.mean()))
    return {
        "naive (last week)": np.full(horizon, train[-1]),
        "mean of last 4 weeks": np.full(horizon, train[-4:].mean()),
        "median of last 8 weeks": np.full(horizon, np.median(train[-8:])),
        "same week last year": seasonal,
        "exponential smoothing": np.full(horizon, level),
    }


def score(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float]:
    nonzero = actual > 0
    return {
        "MAE (£/week)": float(np.mean(np.abs(actual - predicted))),
        "MAPE": float(np.mean(np.abs(actual[nonzero] - predicted[nonzero]) / actual[nonzero]))
        if nonzero.any() else float("nan"),
        "total error": float((predicted.sum() - actual.sum()) / actual.sum())
        if actual.sum() else float("nan"),
    }


def _bigquery_forecasts(wh: Warehouse, cutoff: pd.Timestamp, horizon: int) -> dict[str, pd.DataFrame]:
    from google.cloud import bigquery

    client = wh.client  # type: ignore[attr-defined]
    dataset = bigquery.Dataset(f"{wh.project}.{ML_DATASET}")  # type: ignore[attr-defined]
    dataset.location = client.location
    client.create_dataset(dataset, exists_ok=True)

    params = {"project": wh.project, "cutoff": cutoff.date().isoformat(), "horizon": horizon}  # type: ignore[attr-defined]
    render = lambda name: (SQL_DIR / name).read_text(encoding="utf-8").format(**params)  # noqa: E731
    results = {"TimesFM (AI.FORECAST)": wh.query(render("timesfm_forecast.sql"))}
    wh.query(render("arima_plus_train.sql"))
    results["ARIMA_PLUS (BigQuery ML)"] = wh.query(render("arima_plus_forecast.sql"))
    for df in results.values():
        df["week_start"] = pd.to_datetime(df["week_start"])
    return results


def run_backtest(wh: Warehouse | None = None, engine: str = "local", horizon: int = 12) -> str:
    wh = wh or get_warehouse("bigquery" if engine == "bigquery" else None)
    series = weekly_series(wh)
    rows: list[dict] = []
    cloud: dict[str, pd.DataFrame] = {}

    if engine == "bigquery":
        cutoff = series.groupby("account_id")["week_start"].apply(lambda s: s.iloc[-horizon]).min()
        cloud = _bigquery_forecasts(wh, cutoff, horizon)

    for account_id, g in series.groupby("account_id"):
        values = g[TARGET].to_numpy()
        train, test = values[:-horizon], values[-horizon:]
        test_weeks = g["week_start"].iloc[-horizon:].to_numpy()
        for model, predicted in baseline_forecasts(train, horizon).items():
            rows.append({"model": model, "account": account_id, **score(test, predicted)})
        for model, df in cloud.items():
            f = df[df["account_id"] == account_id].set_index("week_start")["forecast_value"]
            predicted = f.reindex(test_weeks).to_numpy(dtype=float)
            if np.isnan(predicted).any():
                continue
            rows.append({"model": model, "account": account_id, **score(test, predicted)})

    results = pd.DataFrame(rows)
    summary = (results.groupby("model")[["MAE (£/week)", "MAPE", "total error"]]
               .agg(lambda s: s.abs().mean()).sort_values("MAE (£/week)"))
    best = summary.index[0]

    fmt = summary.copy()
    fmt["MAE (£/week)"] = fmt["MAE (£/week)"].map("£{:,.2f}".format)
    fmt["MAPE"] = fmt["MAPE"].map("{:.1%}".format)
    fmt["total error"] = fmt["total error"].map("{:.1%}".format)
    report = "\n".join([
        "# Forecast backtest - weekly discretionary spend",
        "",
        f"Generated {datetime.now():%Y-%m-%d %H:%M}. Hold-out: last {horizon} complete weeks per "
        f"account; averaged over {results['account'].nunique()} accounts. "
        "'total error' = how far off the whole period's spend was (absolute).",
        "",
        fmt.reset_index().to_markdown(index=False),
        "",
        f"Best so far: **{best}**." + (
            "" if engine == "bigquery" else
            " Run `pfa forecast --engine bigquery` to add TimesFM and ARIMA_PLUS."),
    ])
    REPORTS_DIR.mkdir(exist_ok=True)
    (REPORTS_DIR / f"forecast_backtest_{engine}.md").write_text(report + "\n", encoding="utf-8")
    return report
