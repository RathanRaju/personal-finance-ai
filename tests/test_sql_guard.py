from __future__ import annotations

import pytest

from pfa.ai.text_to_sql import UnsafeSQL, guard_sql, results_match

BLOCKED = [
    "delete from fct_transactions",
    "update dim_account set current_balance = 1e9",
    "drop table fct_transactions",
    "create table x as select 1",
    "select 1; drop table dim_account",
    "select * from pfa_eval.labels_anomalies",   # ground truth must stay unseen
    "select * from pfa_raw.transactions",        # raw data is not exposed
    "select * from information_schema.tables",
    "select * from read_csv('/etc/passwd')",
    "select * from read_parquet('*.parquet')",
    "select getenv('HOME')",
    "attach 'other.duckdb'",
    "copy fct_transactions to 'out.csv'",
    "not even sql",
]


@pytest.mark.parametrize("sql", BLOCKED)
def test_blocks_unsafe_sql(sql):
    with pytest.raises(UnsafeSQL):
        guard_sql(sql, read="duckdb", write="duckdb")


def test_allows_select_and_qualifies_tables():
    out = guard_sql("select sum(spend_amount) from fct_transactions where account_id = 'a'",
                    read="duckdb", write="duckdb")
    assert "pfa_marts.fct_transactions" in out
    assert out.upper().endswith("LIMIT 200")


def test_ctes_are_allowed():
    out = guard_sql("with t as (select * from fct_monthly_spend) select count(*) from t",
                    read="duckdb", write="duckdb")
    assert "pfa_marts.fct_monthly_spend" in out


def test_bigquery_gets_project_and_limit_cap():
    out = guard_sql("select * from dim_account limit 100000", read="duckdb", write="bigquery",
                    qualify_project="my-proj")
    assert "`my-proj`.pfa_marts.dim_account" in out
    assert "LIMIT 200" in out


def test_result_matching_tolerance():
    import pandas as pd

    expected = pd.DataFrame({"total": [100.0]})
    assert results_match(expected, pd.DataFrame({"x": [100.5]}))
    assert not results_match(expected, pd.DataFrame({"x": [103.0]}))
    assert not results_match(expected, pd.DataFrame({"x": [100.0, 1.0]}))
