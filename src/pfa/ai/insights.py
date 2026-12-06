"""Turn computed facts into plain-English insights.

With a Gemini key: the LLM writes the wording, picks what matters most and suggests
an action - from the facts only. A guardrail then rejects any insight that quotes a
£ amount not present in the facts (a hallucinated number).

Without a key (or if the call fails): template wording straight from the facts, so
the app always works.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

from ..warehouse import Warehouse
from .facts import AccountFacts, compute_facts, numbers_in
from .llm import LLMUnavailable, generate_json

SYSTEM_PROMPT = """You are a careful money assistant for a UK bank customer.
You receive FACTS that a data pipeline has already calculated. Your job is to explain
them clearly and suggest one practical next step for each.

Rules:
- Use only the facts given. Never calculate, estimate or invent a number.
- Every £ amount you write must appear in the facts exactly as given.
- Plain, warm, specific English. No jargon. 1-2 sentences per message.
- This is budgeting help, not regulated financial advice: never recommend investments,
  pensions, loans, credit cards or specific financial products.
- Order by what matters most to the person right now. At most 5 insights.
"""


class Insight(BaseModel):
    title: str = Field(description="Short headline, max 8 words")
    message: str = Field(description="1-2 sentences explaining the fact")
    action: str = Field(description="One practical next step")
    priority: Literal["high", "medium", "low"]
    fact_keys: list[str] = Field(description="Keys of the facts this insight is based on")
    monthly_saving_gbp: float | None = Field(
        default=None, description="Monthly saving if a fact states one, else null")


class InsightList(BaseModel):
    insights: list[Insight]


@dataclass
class InsightResult:
    account: AccountFacts
    insights: list[Insight]
    source: str  # "gemini" or "offline"
    rejected: list[tuple[Insight, str]] = field(default_factory=list)
    note: str = ""

    def to_markdown(self) -> str:
        lines = [f"# Insights for {self.account.owner_name} (as of {self.account.as_of:%d %b %Y})",
                 f"_Source: {self.source}{'. ' + self.note if self.note else ''}_", ""]
        for i in self.insights:
            saving = (f" Saving: £{i.monthly_saving_gbp:,.2f}/month."
                      if i.monthly_saving_gbp else "")
            lines += [f"**{i.title}** ({i.priority})", "", f"{i.message} {i.action}{saving}", ""]
        if self.rejected:
            lines += ["Rejected by the guardrail:", ""]
            lines += [f"- {i.title}: {why}" for i, why in self.rejected]
        return "\n".join(lines)


def check_numbers(text: str, allowed: list[float], tolerance: float = 0.01) -> list[float]:
    """Return the £ amounts in ``text`` that don't match any allowed number."""
    return [n for n in numbers_in(text)
            if not any(abs(n - a) <= max(tolerance, 0.005 * abs(a)) for a in allowed)]


def apply_guardrail(insights: list[Insight], facts: AccountFacts
                    ) -> tuple[list[Insight], list[tuple[Insight, str]]]:
    allowed = facts.allowed_numbers()
    known_keys = {f.key for f in facts.facts}
    kept, rejected = [], []
    for insight in insights:
        unknown = check_numbers(f"{insight.message} {insight.action}", allowed)
        if unknown:
            rejected.append((insight, f"amounts not in the facts: {unknown}"))
        elif not set(insight.fact_keys) <= known_keys:
            rejected.append((insight, f"cites unknown facts: {insight.fact_keys}"))
        elif insight.monthly_saving_gbp and check_numbers(
                f"£{insight.monthly_saving_gbp}", allowed):
            rejected.append((insight, "saving figure not in the facts"))
        else:
            kept.append(insight)
    return kept, rejected


def offline_insights(facts: AccountFacts) -> list[Insight]:
    order = {"act": 0, "watch": 1, "info": 2}
    priority = {"act": "high", "watch": "medium", "info": "low"}
    return [
        Insight(title=f.title, message=f.detail, action=f.action,
                priority=priority[f.severity], fact_keys=[f.key],
                monthly_saving_gbp=f.monthly_saving)
        for f in sorted(facts.facts, key=lambda f: order[f.severity])
    ][:5]


def generate_insights(wh: Warehouse, account_id: str, use_llm: bool = True,
                      llm=generate_json) -> InsightResult:
    facts = compute_facts(wh, account_id)
    if not use_llm:
        return InsightResult(facts, offline_insights(facts), "offline", note="Templates only.")
    payload = {
        "owner": facts.owner_name,
        "as_of": facts.as_of.isoformat(),
        "current_balance_gbp": facts.current_balance,
        "facts": [{k: v for k, v in f.as_dict().items() if k != "numbers"} for f in facts.facts],
    }
    try:
        result = llm(f"FACTS:\n{json.dumps(payload, indent=2, default=str)}", InsightList,
                     SYSTEM_PROMPT)
    except LLMUnavailable as exc:
        return InsightResult(facts, offline_insights(facts), "offline", note=str(exc))
    kept, rejected = apply_guardrail(result.insights, facts)
    if not kept:
        return InsightResult(facts, offline_insights(facts), "offline", rejected,
                             note="Every Gemini insight failed the guardrail.")
    return InsightResult(facts, kept, "gemini", rejected)
