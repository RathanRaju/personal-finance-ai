"""Score the pipeline against the generator's ground truth.

* Categorisation: how many transactions each step covers, and how accurate it is.
* Anomaly flags:  precision and recall of the dbt rules (and optionally an
                  Isolation Forest) against the injected anomalies.

Labels are read from the generated CSVs, never from the warehouse marts, so a model
can't accidentally see them.
"""

from __future__ import annotations

from datetime import datetime

import pandas as pd

from ..config import DATA_DIR, REPORTS_DIR
from ..warehouse import Warehouse, get_warehouse, read_table


def _labels() -> tuple[pd.DataFrame, pd.DataFrame]:
    cats, anoms = DATA_DIR / "labels_categories.csv", DATA_DIR / "labels_anomalies.csv"
    if not cats.exists():
        raise FileNotFoundError("Labels not found - run `pfa generate` first.")
    return pd.read_csv(cats), pd.read_csv(anoms)


def _pct(x: float) -> str:
    return f"{x:.1%}"


def categorisation_report(txns: pd.DataFrame, labels: pd.DataFrame) -> tuple[str, dict]:
    df = txns[["transaction_id", "category", "category_source"]].merge(labels, on="transaction_id")
    df["correct"] = df["category"] == df["true_category"]
    rows = []
    for source, g in df.groupby("category_source"):
        rows.append({"step": source, "transactions": len(g), "share": _pct(len(g) / len(df)),
                     "accuracy": _pct(g["correct"].mean())})
    metrics = {"coverage_rules": (df.category_source == "rule").mean(),
               "coverage_llm": (df.category_source == "llm").mean(),
               "accuracy_overall": df["correct"].mean()}
    md = [
        "## Categorisation",
        "",
        pd.DataFrame(rows).to_markdown(index=False),
        "",
        f"Overall accuracy (uncategorised counts as wrong): **{_pct(metrics['accuracy_overall'])}**",
    ]
    wrong = df[~df.correct & (df.category_source != "none")]
    if len(wrong):
        top = (wrong.groupby(["true_category", "category"]).size().sort_values(ascending=False)
               .head(10).rename("transactions").reset_index())
        md += ["", "Most common mistakes:", "", top.to_markdown(index=False)]
    return "\n".join(md), metrics


def _precision_recall(flagged: set[str], labelled: set[str]) -> tuple[float, float]:
    tp = len(flagged & labelled)
    return (tp / len(flagged) if flagged else 0.0, tp / len(labelled) if labelled else 0.0)


def anomaly_report(flags: pd.DataFrame, labels: pd.DataFrame,
                   ml_scores: pd.DataFrame | None = None) -> tuple[str, dict]:
    labelled = set(labels["transaction_id"])
    flagged = set(flags["transaction_id"])
    precision, recall = _precision_recall(flagged, labelled)

    by_rule = []
    for rule, g in flags.groupby("anomaly_type"):
        ids = set(g["transaction_id"])
        by_rule.append({"rule": rule, "flags": len(ids), "true positives": len(ids & labelled),
                        "precision": _pct(len(ids & labelled) / len(ids))})
    by_label = []
    for kind, g in labels.groupby("anomaly_type"):
        ids = set(g["transaction_id"])
        by_label.append({"injected anomaly": kind, "count": len(ids),
                         "caught": len(ids & flagged), "recall": _pct(len(ids & flagged) / len(ids))})

    metrics = {"rules_precision": precision, "rules_recall": recall}
    md = [
        "## Anomaly detection (rules in dbt)",
        "",
        f"Transaction-level precision **{_pct(precision)}**, recall **{_pct(recall)}** "
        f"({len(flagged)} flagged, {len(labelled)} injected).",
        "",
        pd.DataFrame(by_rule).to_markdown(index=False),
        "",
        pd.DataFrame(by_label).to_markdown(index=False),
    ]
    false_positives = flags[~flags.transaction_id.isin(labelled)].copy()
    false_positives["transaction_date"] = pd.to_datetime(false_positives["transaction_date"]).dt.date
    false_positives["amount"] = false_positives["amount"].astype(float).round(2)
    if len(false_positives):
        md += ["", "False positives (worth reading - most are real but expected events):", "",
               false_positives[["transaction_date", "merchant_name", "amount", "anomaly_type"]]
               .head(15).to_markdown(index=False)]

    if ml_scores is not None:
        k = len(labelled)
        top = set(ml_scores.nlargest(k, "ml_score")["transaction_id"])
        ml_p, ml_r = _precision_recall(top, labelled)
        metrics.update({"ml_precision_at_k": ml_p, "ml_recall_at_k": ml_r})
        md += ["", "## Anomaly detection (Isolation Forest, top-k)", "",
               f"Flagging the top {k} scores: precision **{_pct(ml_p)}**, recall **{_pct(ml_r)}**.",
               "Rules know *what* to look for; the model only knows what is unusual. "
               "Combining them (rules for known patterns, model for the rest) is the next step."]
    return "\n".join(md), metrics


def run_evaluation(wh: Warehouse | None = None, with_ml: bool = False) -> str:
    wh = wh or get_warehouse()
    cat_labels, anomaly_labels = _labels()
    txns = read_table(wh, "fct_transactions")
    flags = read_table(wh, "fct_anomaly_flags")

    cat_md, _ = categorisation_report(txns, cat_labels)
    ml_scores = None
    if with_ml:
        from .anomaly_model import score_transactions

        ml_scores = score_transactions(txns)
    anomaly_md, _ = anomaly_report(flags, anomaly_labels, ml_scores)

    report = "\n\n".join([
        f"# Evaluation report\n\nGenerated {datetime.now():%Y-%m-%d %H:%M} on the synthetic "
        "dataset. The rules were written alongside the generator, so treat high scores as "
        "proof the plumbing works - the real test is the false-positive list and real data.",
        cat_md, anomaly_md,
    ])
    REPORTS_DIR.mkdir(exist_ok=True)
    (REPORTS_DIR / "evaluation.md").write_text(report + "\n", encoding="utf-8")
    return report
