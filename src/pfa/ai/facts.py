"""Facts about one account, computed in Python/SQL - never by the LLM.

This is the "SQL computes, the LLM explains" half of the design. Each Fact carries
the exact £ numbers it is allowed to be described with; the insight guardrail
rejects any LLM sentence that mentions a £ amount not found here.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta

import numpy as np
import pandas as pd

from ..warehouse import Warehouse, read_table

INCOME_CATEGORIES = {"Salary", "Benefits", "Student finance", "Freelance income"}
FLEXIBLE_CATEGORIES = ("Takeaways", "Eating out", "Shopping", "Entertainment")


@dataclass
class Fact:
    key: str
    title: str
    detail: str
    severity: str  # "act" | "watch" | "info"
    numbers: list[float] = field(default_factory=list)
    action: str = ""
    monthly_saving: float | None = None

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class AccountFacts:
    account_id: str
    owner_name: str
    as_of: date
    current_balance: float
    facts: list[Fact]
    projection: pd.DataFrame  # date, balance - for the app's chart

    def allowed_numbers(self) -> list[float]:
        return [self.current_balance] + [n for f in self.facts for n in f.numbers]


def _gbp(x: float) -> str:
    return f"-£{abs(x):,.2f}" if x < 0 else f"£{x:,.2f}"


def numbers_in(text: str) -> list[float]:
    """Every £ amount in a piece of text, e.g. "£1,049.00" -> 1049.0."""
    return [float(m.replace(",", "")) for m in re.findall(r"£\s?(\d[\d,]*(?:\.\d+)?)", text)]


def _regular_incomes(txns: pd.DataFrame, as_of: date) -> list[tuple[str, date, float]]:
    """Income streams still being paid, with their next expected date and typical amount.

    A stream counts if it paid in the last 40 days and either pays roughly monthly or
    4-weekly, or is a salary/benefit seen once so far (assumed monthly).
    """
    income = txns[(txns.direction == "in") & txns.category.isin(INCOME_CATEGORIES)
                  & (txns.transaction_date > as_of - timedelta(days=120))]
    streams = []
    for name, g in income.groupby("merchant_name"):
        daily = g.groupby("transaction_date").amount.sum().sort_index()
        dates = list(daily.index)
        if (as_of - dates[-1]).days > 40:
            continue
        if len(dates) >= 2:
            gap = float(np.median([(b - a).days for a, b in zip(dates, dates[1:], strict=False)]))
            if not 25 <= gap <= 35:
                continue
        elif g.category.iloc[0] in ("Salary", "Benefits"):
            gap = 30.0
        else:
            continue
        expected = dates[-1] + timedelta(days=round(gap))
        while expected <= as_of:
            expected += timedelta(days=round(gap))
        streams.append((str(name), expected, float(daily.tail(3).median())))
    return streams


def _projection(balance: float, as_of: date, end: date, recurring: pd.DataFrame,
                daily_flexible: float, incomes: list[tuple[str, date, float]]) -> pd.DataFrame:
    """Day-by-day balance: known recurring payments + typical daily spending."""
    scheduled: dict[date, float] = {}
    for _, r in recurring.iterrows():
        step = 28 if r.cadence == "four_weekly" else 7 if r.cadence == "weekly" else 30
        due = r.next_expected_date
        while due <= end:
            if due > as_of:
                scheduled[due] = scheduled.get(due, 0.0) + float(r.latest_amount)
            due += timedelta(days=step)
    for _, when, amount in incomes:
        if as_of < when <= end:
            scheduled[when] = scheduled.get(when, 0.0) - amount
    rows, running, day = [{"date": as_of, "balance": round(balance, 2)}], balance, as_of
    while day < end:
        day += timedelta(days=1)
        running -= scheduled.get(day, 0.0) + daily_flexible
        rows.append({"date": day, "balance": round(running, 2)})
    return pd.DataFrame(rows)


def compute_facts(wh: Warehouse, account_id: str) -> AccountFacts:
    account = read_table(wh, "dim_account", account_id).iloc[0]
    txns = read_table(wh, "fct_transactions", account_id)
    txns["transaction_date"] = pd.to_datetime(txns["transaction_date"]).dt.date
    for col in ("amount", "abs_amount", "spend_amount"):
        txns[col] = txns[col].astype(float)
    recurring = read_table(wh, "fct_recurring_payments", account_id)
    recurring["next_expected_date"] = pd.to_datetime(recurring["next_expected_date"]).dt.date
    recurring["latest_amount"] = recurring["latest_amount"].astype(float)
    weekly = read_table(wh, "fct_weekly_spend", account_id)
    flags = read_table(wh, "fct_anomaly_flags", account_id)
    flags["transaction_date"] = pd.to_datetime(flags["transaction_date"]).dt.date

    as_of = pd.to_datetime(account.last_transaction_date).date()
    balance = float(account.current_balance)
    facts: list[Fact] = []

    # 1. Balance projection to the next payday (or 30 days if income is irregular).
    incomes = _regular_incomes(txns, as_of)
    payday = max(incomes, key=lambda i: i[2]) if incomes else None
    income_name, income_day, income_amount = payday if payday else ("", None, 0.0)
    end = income_day or as_of + timedelta(days=30)
    weekly = weekly[weekly.is_complete_week.astype(bool)]
    daily_flexible = float(np.median(weekly.discretionary_spend.astype(float).tail(8))) / 7
    active_out = recurring[recurring.is_active.astype(bool)]
    projection = _projection(balance, as_of, end, active_out, daily_flexible, incomes)
    future = projection[projection.date > as_of]
    before_income = future[future.date < end] if income_day else future
    low = before_income.loc[before_income.balance.idxmin()] if len(before_income) else None
    if low is not None:
        low_balance, low_day = float(low.balance), low.date
        when = (f"before your next {income_name} payment (around {income_day:%d %B})"
                if income_day else "over the next 30 days (no regular income detected)")
        severity = "act" if low_balance < 0 else "watch" if low_balance < 200 else "info"
        facts.append(Fact(
            key="projected_low_balance",
            title="Lowest point before payday" if income_day else "Lowest point in 30 days",
            detail=(f"Your balance is projected to bottom out at {_gbp(low_balance)} on "
                    f"{low_day:%d %B} {when}, after known bills and your usual spending."),
            severity=severity,
            numbers=[round(low_balance, 2), round(balance, 2), round(income_amount, 2)],
            action=("Move money in or delay a flexible purchase until payday."
                    if low_balance < 0 else "No action needed - you stay in credit."),
        ))

    # 2. Flexible categories running hotter than usual (last 30 days vs the 3 months
    #    before). Recurring bills are excluded - their timing would cause false alarms.
    spend = txns[txns.is_spending.astype(bool)]
    flexible_spend = spend[~spend.is_recurring_payment.astype(bool)
                           & (spend.category != "Uncategorised")]
    recent = flexible_spend[flexible_spend.transaction_date > as_of - timedelta(days=30)]
    baseline = flexible_spend[(flexible_spend.transaction_date <= as_of - timedelta(days=30))
                              & (flexible_spend.transaction_date > as_of - timedelta(days=120))]
    recent_by = recent.groupby("category").spend_amount.sum()
    usual_by = baseline.groupby("category").spend_amount.sum() / 3
    changes = []
    for category, amount in recent_by.items():
        usual = float(usual_by.get(category, 0.0))
        if amount - usual >= 30 and (usual == 0 or amount / usual >= 1.25):
            changes.append((category, float(amount), usual))
    for category, amount, usual in sorted(changes, key=lambda c: c[2] - c[1])[:3]:
        extra = round(amount - usual, 2)
        facts.append(Fact(
            key=f"category_up_{category.lower().replace(' ', '_').replace('&', 'and')}",
            title=f"{category} is up",
            detail=(f"{category}: {_gbp(amount)} in the last 30 days vs a usual "
                    f"{_gbp(usual)} a month ({_gbp(extra)} more)." if usual else
                    f"{category}: {_gbp(amount)} in the last 30 days, with nothing in the "
                    "3 months before."),
            severity="watch",
            numbers=[round(amount, 2), round(usual, 2), extra],
            action=f"Check whether the extra {category.lower()} spending was planned.",
        ))

    # 3. Subscriptions and recent price rises.
    subs = recurring[(recurring.category == "Subscriptions") & recurring.is_active.astype(bool)]
    if len(subs):
        monthly = float(subs.latest_amount.sum())
        yearly = float(subs.annualised_cost.astype(float).sum())
        names = ", ".join(subs.sort_values("latest_amount", ascending=False).merchant_name)
        facts.append(Fact(
            key="subscriptions_total",
            title=f"{len(subs)} active subscriptions",
            detail=(f"You pay {_gbp(monthly)} a month ({_gbp(yearly)} a year) for {len(subs)} "
                    f"subscriptions: {names}."),
            severity="info",
            numbers=[round(monthly, 2), round(yearly, 2)] + [
                round(float(x), 2) for x in subs.latest_amount],
            action="Cancel any you have not used in the last month.",
            monthly_saving=None,
        ))
    rises = flags[(flags.anomaly_type == "recurring_price_change") & (flags.severity == "medium")
                  & (flags.transaction_date > as_of - timedelta(days=120))]
    for _, r in rises.iterrows():
        row = recurring[recurring.merchant_name == r.merchant_name]
        if row.empty or pd.isna(row.iloc[0].previous_amount):
            continue
        new, old = float(row.iloc[0].latest_amount), float(row.iloc[0].previous_amount)
        if new <= old:
            continue
        mult = 13 if row.iloc[0].cadence == "four_weekly" else 12
        yearly_extra = round((new - old) * mult, 2)
        facts.append(Fact(
            key=f"price_rise_{r.merchant_name.lower().replace(' ', '_')}",
            title=f"{r.merchant_name} went up",
            detail=(f"{r.merchant_name} rose from {_gbp(old)} to {_gbp(new)} "
                    f"- {_gbp(yearly_extra)} more a year."),
            severity="watch",
            numbers=[round(old, 2), round(new, 2), yearly_extra],
            action="Check for a cheaper plan or a retention offer before the next payment.",
            monthly_saving=round(new - old, 2),
        ))

    # 4. Recent alerts: duplicates, new subscriptions, unusual or suspicious spends.
    recent_flags = flags[(flags.anomaly_type != "recurring_price_change")
                         & (flags.transaction_date > as_of - timedelta(days=60))]
    for _, f in recent_flags.sort_values("transaction_date", ascending=False).head(4).iterrows():
        amount = float(f.amount)
        facts.append(Fact(
            key=f"alert_{f.transaction_id[:8]}",
            title=f.anomaly_type.replace("_", " ").capitalize(),
            detail=f"{f.transaction_date:%d %B}: {f.reason}.",
            severity="act" if f.severity == "high" else "watch",
            numbers=[round(amount, 2), *numbers_in(f.reason)],
            action={"duplicate_charge": "Ask the merchant to refund the duplicate.",
                    "suspicious_card_spend": "If you don't recognise it, freeze your card and "
                                             "call your bank.",
                    "new_subscription": "Keep it only if you meant to sign up."}.get(
                f.anomaly_type, "Check this payment was expected."),
            monthly_saving=amount if f.anomaly_type == "new_subscription" else None,
        ))

    # 5. One concrete saving lever: trim the biggest flexible category by 20%.
    flexible = (spend[spend.transaction_date > as_of - timedelta(days=90)]
                .groupby("category").spend_amount.sum() / 3).reindex(FLEXIBLE_CATEGORIES).dropna()
    if len(flexible):
        category, monthly = flexible.idxmax(), float(flexible.max())
        saving = round(monthly * 0.2, 2)
        facts.append(Fact(
            key="saving_lever",
            title=f"Biggest flexible spend: {category}",
            detail=(f"{category} averages {_gbp(monthly)} a month over the last 3 months. "
                    f"Cutting it by a fifth would save {_gbp(saving)} a month "
                    f"({_gbp(saving * 12)} a year)."),
            severity="info",
            numbers=[round(monthly, 2), saving, round(saving * 12, 2)],
            action=f"Set a monthly {category.lower()} budget of {_gbp(monthly - saving)}.",
            monthly_saving=saving,
        ))
        facts[-1].numbers.append(round(monthly - saving, 2))

    return AccountFacts(account_id, str(account.owner_name), as_of, balance, facts, projection)
