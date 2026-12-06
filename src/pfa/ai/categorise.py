"""Categorise merchants the rules don't know, with Gemini, and cache the answers.

The cache is the dbt seed ``merchant_llm_cache.csv``: committed to git, reviewed like
code, and read by dbt on the next build. Each unknown merchant is sent to the model
once - never again - which keeps the free-tier quota (and any cost) negligible.
"""

from __future__ import annotations

import csv
from datetime import UTC, datetime

import pandas as pd
from pydantic import BaseModel, Field

from ..config import DBT_DIR, LLM_CACHE_SEED, get_settings
from ..warehouse import Warehouse, get_warehouse, read_table
from .llm import generate_json

SYSTEM_PROMPT = """You categorise UK bank transaction descriptors.
For each merchant_key, give a clean, human merchant name and exactly one category from
the allowed list. Use the sample descriptions, direction (money in/out) and typical
amount as clues. If unsure, pick the closest category and lower the confidence.
Allowed categories: {categories}
"""


class MerchantCategory(BaseModel):
    merchant_key: str
    merchant_name: str = Field(description="Clean name, e.g. 'Little Acorns Nursery'")
    category: str
    confidence: float = Field(ge=0, le=1)


class MerchantBatch(BaseModel):
    merchants: list[MerchantCategory]


def allowed_categories() -> list[str]:
    df = pd.read_csv(DBT_DIR / "seeds" / "categories.csv")
    return [c for c in df["category"] if c != "Uncategorised"]


def unknown_merchants(wh: Warehouse) -> pd.DataFrame:
    txns = read_table(wh, "fct_transactions")
    unknown = txns[txns["category_source"] == "none"]
    cached = set(pd.read_csv(LLM_CACHE_SEED)["merchant_key"]) if LLM_CACHE_SEED.exists() else set()
    summary = (unknown.groupby("merchant_key")
               .agg(transactions=("transaction_id", "count"),
                    direction=("direction", lambda s: s.mode().iloc[0]),
                    typical_amount=("abs_amount", "median"),
                    sample=("raw_description", "first"))
               .reset_index().sort_values("transactions", ascending=False))
    return summary[~summary["merchant_key"].isin(cached)]


def categorise_unknown_merchants(limit: int = 50, batch_size: int = 25, wh: Warehouse | None = None,
                                 llm=generate_json) -> int:
    wh = wh or get_warehouse()
    todo = unknown_merchants(wh).head(limit)
    if todo.empty:
        return 0
    categories = allowed_categories()
    system = SYSTEM_PROMPT.format(categories=", ".join(categories))
    rows = []
    for start in range(0, len(todo), batch_size):
        batch = todo.iloc[start:start + batch_size]
        prompt = batch.assign(typical_amount=batch["typical_amount"].astype(float).round(2)) \
            .to_json(orient="records", indent=1)
        result = llm(prompt, MerchantBatch, system)
        wanted = set(batch["merchant_key"])
        for item in result.merchants:
            if item.merchant_key in wanted and item.category in categories:
                rows.append({
                    "merchant_key": item.merchant_key,
                    "merchant_name": item.merchant_name.strip(),
                    "category": item.category,
                    "confidence": round(item.confidence, 2),
                    "model": get_settings().gemini_model,
                    "classified_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                })
                wanted.discard(item.merchant_key)

    # Plain "\n" line endings: the csv module defaults to "\r\n", and a seed file with
    # mixed endings makes DuckDB's CSV sniffer fail during `dbt seed`.
    existing = LLM_CACHE_SEED.read_bytes() if LLM_CACHE_SEED.exists() else b""
    with LLM_CACHE_SEED.open("a", newline="", encoding="utf-8") as handle:
        if existing and not existing.endswith(b"\n"):
            handle.write("\n")
        writer = csv.DictWriter(handle, lineterminator="\n",
                                fieldnames=["merchant_key", "merchant_name", "category",
                                            "confidence", "model", "classified_at"])
        writer.writerows(rows)
    return len(rows)
