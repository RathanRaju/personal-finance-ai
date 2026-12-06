"""The AI layer, tested with stub LLMs - no API key or network needed."""

from __future__ import annotations

import pytest
import yaml

from pfa.ai import categorise as categorise_module
from pfa.ai.facts import compute_facts, numbers_in
from pfa.ai.insights import Insight, InsightList, apply_guardrail, check_numbers, generate_insights
from pfa.ai.text_to_sql import EVAL_FILE, SQLAnswer, ask, run_eval_set


def test_numbers_in_reads_pounds():
    assert numbers_in("From £10.99 to £1,049.00, not 12") == [10.99, 1049.0]


def test_check_numbers_flags_unknown_amounts():
    assert check_numbers("You spent £120.00", [120.0]) == []
    assert check_numbers("You spent £125.00", [120.0]) == [125.0]


def test_facts_exist_for_every_account(snapshot_wh, account_ids):
    for account_id in account_ids:
        facts = compute_facts(snapshot_wh, account_id)
        assert facts.facts, account_id
        assert {"projected_low_balance", "saving_lever"} <= {f.key for f in facts.facts}
        assert len(facts.projection) >= 20


def test_offline_insights_pass_the_same_guardrail(snapshot_wh, account_ids):
    for account_id in account_ids:
        result = generate_insights(snapshot_wh, account_id, use_llm=False)
        kept, rejected = apply_guardrail(result.insights, result.account)
        assert not rejected and kept


def test_guardrail_rejects_hallucinated_numbers(snapshot_wh, account_ids):
    def lying_llm(prompt, schema, system):
        return InsightList(insights=[
            Insight(title="Made up", message="You could save £9,999.00 a month.", action="Do it.",
                    priority="high", fact_keys=["saving_lever"]),
        ])

    result = generate_insights(snapshot_wh, account_ids[0], llm=lying_llm)
    assert result.source == "offline"  # every LLM insight was rejected -> safe fallback
    assert result.rejected and "9999" in result.rejected[0][1]


def test_guardrail_keeps_grounded_llm_output(snapshot_wh, account_ids):
    facts = compute_facts(snapshot_wh, account_ids[0])
    lever = next(f for f in facts.facts if f.key == "saving_lever")

    def honest_llm(prompt, schema, system):
        return InsightList(insights=[Insight(
            title="Small cut, real saving", message=lever.detail, action=lever.action,
            priority="medium", fact_keys=["saving_lever"],
            monthly_saving_gbp=lever.monthly_saving)])

    result = generate_insights(snapshot_wh, account_ids[0], llm=honest_llm)
    assert result.source == "gemini" and len(result.insights) == 1


def test_ask_runs_guarded_sql_from_the_llm(snapshot_wh):
    cases = yaml.safe_load(EVAL_FILE.read_text(encoding="utf-8"))["questions"]
    lookup = {c["question"]: c["reference_sql"] for c in cases}

    def stub(question, schema, system):
        return SQLAnswer(sql=lookup[question], explanation="stub")

    assert "100%" in run_eval_set(snapshot_wh, llm=stub).splitlines()[0]


def test_ask_blocks_a_malicious_llm(snapshot_wh):
    def evil(question, schema, system):
        return SQLAnswer(sql="select * from read_csv('/etc/passwd')", explanation="oops")

    result = ask(snapshot_wh, "anything", "acc_priya_current", llm=evil)
    assert result.error and result.error.startswith("Blocked")


def test_categorise_appends_only_valid_answers(snapshot_wh, tmp_path, monkeypatch):
    cache = tmp_path / "merchant_llm_cache.csv"
    cache.write_text("merchant_key,merchant_name,category,confidence,model,classified_at\n")
    monkeypatch.setattr(categorise_module, "LLM_CACHE_SEED", cache)
    unknown = categorise_module.unknown_merchants(snapshot_wh)
    keys = list(unknown["merchant_key"].head(2))

    def stub(prompt, schema, system):
        return categorise_module.MerchantBatch(merchants=[
            categorise_module.MerchantCategory(merchant_key=keys[0], merchant_name="Good",
                                               category="Housing", confidence=0.9),
            categorise_module.MerchantCategory(merchant_key=keys[1], merchant_name="Bad",
                                               category="Not a category", confidence=0.9),
        ])

    added = categorise_module.categorise_unknown_merchants(limit=2, wh=snapshot_wh, llm=stub)
    assert added == 1
    assert keys[0] in cache.read_text() and "Bad" not in cache.read_text()
    # One kind of line ending only, or `dbt seed` on DuckDB can't read the file.
    assert b"\r" not in cache.read_bytes()


def _quota_error(per_day: bool):
    from google.genai import errors

    quota = "GenerateRequestsPerDayPerProjectPerModel-FreeTier" if per_day else \
        "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"
    return errors.ClientError(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED",
                                              "message": f"Quota exceeded. quotaId: {quota}"}})


def test_daily_quota_fails_fast_without_waiting(monkeypatch):
    import time

    from google import genai

    from pfa.ai import llm
    from pfa.ai.insights import InsightList

    calls = []

    class FakeModels:
        def generate_content(self, **kwargs):
            calls.append(kwargs)
            raise _quota_error(per_day=True)

    class FakeClient:
        def __init__(self, api_key=None):
            self.models = FakeModels()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(genai, "Client", FakeClient)
    monkeypatch.setattr(time, "sleep", lambda s: (_ for _ in ()).throw(AssertionError("slept")))
    with pytest.raises(llm.QuotaExhausted, match="daily request limit"):
        llm.generate_json("hi", InsightList, "system")
    assert len(calls) == 1  # no pointless retries


def test_eval_stops_at_daily_limit_and_scores_only_answered(snapshot_wh):
    from pfa.ai.llm import QuotaExhausted

    cases = yaml.safe_load(EVAL_FILE.read_text(encoding="utf-8"))["questions"]
    lookup = {c["question"]: c["reference_sql"] for c in cases}
    calls = []

    def flaky(question, schema, system):
        calls.append(question)
        if len(calls) > 2:
            raise QuotaExhausted("daily limit")
        return SQLAnswer(sql=lookup[question], explanation="stub")

    report = run_eval_set(snapshot_wh, llm=flaky)
    assert report.startswith("Ask-your-money: **incomplete** - 2 of 2 answered")
    assert "8 not run" in report
    assert len(calls) == 3  # stopped asking once the quota ran out
