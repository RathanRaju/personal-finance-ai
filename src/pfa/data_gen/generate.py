"""Generate a reproducible synthetic UK bank dataset with ground-truth labels.

Outputs (in ``data/synthetic/`` by default):

* ``accounts.csv``          one row per account (persona)
* ``transactions.csv``      what a bank CSV export looks like: no categories, messy
                            descriptions, signed amounts and a running balance
* ``labels_categories.csv`` ground-truth merchant + category per transaction (evaluation only)
* ``labels_anomalies.csv``  injected anomalies the assistant should catch (evaluation only)
* ``manifest.json``         seed, date window and row counts

The label files must never be used as model inputs: they exist so categorisation
and anomaly detection can be scored honestly.
"""

from __future__ import annotations

import calendar
import json
import string
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from .catalogue import MERCHANTS, Merchant
from .personas import PERSONAS, Persona, Recurring

GENERATOR_VERSION = "0.1.0"
DEFAULT_SEED = 42
DEFAULT_END = date(2026, 9, 30)
DEFAULT_MONTHS = 24

_ALNUM = np.array(list(string.ascii_uppercase + string.digits))
_DUPLICATE_CATEGORIES = {"Takeaways", "Shopping", "Eating out", "Groceries"}
_SUSPICIOUS_MERCHANTS = ("sus_globaldealz", "sus_vln", "sus_digi", "sus_bestprice")


@dataclass
class Txn:
    transaction_id: str
    account_id: str
    ts: datetime
    description: str
    amount: float
    transaction_type: str
    merchant_key: str
    true_category: str
    true_merchant: str


def window_for(end: date, months: int) -> tuple[date, date]:
    """First day of the month ``months - 1`` months before ``end``, through ``end``."""
    index = end.year * 12 + (end.month - 1) - (months - 1)
    return date(index // 12, index % 12 + 1, 1), end


def _month_iter(start: date, end: date):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def _shift_weekend(d: date, rule: str) -> date:
    if d.weekday() < 5:
        return d
    if rule == "prev":
        return d - timedelta(days=d.weekday() - 4)
    return d + timedelta(days=7 - d.weekday())


def _amount_on(amounts: tuple[tuple[str, float], ...], d: date) -> float:
    current = amounts[0][1]
    for effective, value in amounts:
        if date.fromisoformat(effective) <= d:
            current = value
    return current


def _in_range(d: date, start: str | None, end: str | None) -> bool:
    if start and d < date.fromisoformat(start):
        return False
    return not (end and d > date.fromisoformat(end))


class _PersonaSimulator:
    def __init__(self, persona: Persona, rng: np.random.Generator, start: date, end: date):
        self.p = persona
        self.rng = rng
        self.start = start
        self.end = end
        self.window_end = datetime.combine(end, time(23, 59, 59))
        self.txns: list[Txn] = []
        self.anomalies: list[dict] = []
        self._stores: dict[str, list[str]] = {}

    # -- helpers -----------------------------------------------------------
    def _new_id(self) -> str:
        return str(uuid.UUID(bytes=self.rng.bytes(16), version=4))

    def _descriptor(self, merchant: Merchant) -> str:
        template = merchant.descriptors[int(self.rng.integers(len(merchant.descriptors)))]
        stores = self._stores.setdefault(
            merchant.key,
            [str(int(self.rng.integers(100, 9999))) for _ in range(int(self.rng.integers(1, 3)))],
        )
        store = stores[int(self.rng.integers(len(stores)))]
        ref = "".join(self.rng.choice(_ALNUM, size=8))
        return template.format(store=store, town=self.p.town, ref=ref)

    def _time(self, d: date, hours: tuple[int, int]) -> datetime:
        start_h, end_h = hours
        minutes = int(self.rng.integers(0, max(1, (end_h - start_h) * 60)))
        seconds = int(self.rng.integers(0, 60))
        return datetime.combine(d, time()) + timedelta(hours=start_h, minutes=minutes,
                                                       seconds=seconds)

    def _add(self, merchant_key: str, ts: datetime, amount: float, direction: str,
             txn_type: str, description: str | None = None) -> Txn | None:
        if ts > self.window_end or ts.date() < self.start:
            return None
        merchant = MERCHANTS[merchant_key]
        signed = round(abs(amount), 2) * (-1 if direction == "out" else 1)
        txn = Txn(self._new_id(), self.p.account_id, ts, description or self._descriptor(merchant),
                  signed, txn_type, merchant.key, merchant.category, merchant.name)
        self.txns.append(txn)
        return txn

    def _label(self, txn: Txn | None, anomaly_type: str, note: str) -> None:
        if txn is not None:
            self.anomalies.append({"transaction_id": txn.transaction_id,
                                   "account_id": txn.account_id,
                                   "anomaly_type": anomaly_type, "note": note})

    def _random_date(self, earliest: date, latest: date) -> date:
        span = max(0, (latest - earliest).days)
        return earliest + timedelta(days=int(self.rng.integers(0, span + 1)))

    # -- generators --------------------------------------------------------
    def recurring(self, r: Recurring) -> None:
        dates: list[date] = []
        if r.schedule == "four_weekly":
            d = date.fromisoformat(r.anchor or self.start.isoformat())
            while d <= self.end:
                if d >= self.start:
                    dates.append(d)
                d += timedelta(days=28)
        else:
            for y, m in _month_iter(self.start, self.end):
                if r.months and m not in r.months:
                    continue
                last = calendar.monthrange(y, m)[1]
                dates.append(date(y, m, last if r.day == -1 else min(r.day, last)))

        previous: float | None = None
        for nominal in dates:
            if not _in_range(nominal, r.start, r.end):
                continue
            amount = _amount_on(r.amounts, nominal)
            paid_on = _shift_weekend(nominal, r.weekend)
            txn = self._add(r.merchant, self._time(paid_on, r.hours), amount, r.direction,
                            r.txn_type)
            if txn and r.direction == "out" and previous is not None and amount != previous:
                self._label(txn, "recurring_price_change", f"{previous:.2f} -> {amount:.2f}")
            if txn:
                previous = amount

    def variable_income(self) -> None:
        for v in self.p.variable_income:
            for y, m in _month_iter(self.start, self.end):
                last = date(y, m, calendar.monthrange(y, m)[1])
                pay_day = last - timedelta(days=(last.weekday() - 4) % 7)  # last Friday
                if not _in_range(pay_day, v.start, v.end):
                    continue
                lo, hi = v.month_ranges.get(m, v.default_range)
                self._add(v.merchant, self._time(pay_day, (1, 3)), float(self.rng.uniform(lo, hi)),
                          "in", v.txn_type)

    def spends(self) -> None:
        d = self.start
        while d <= self.end:
            for s in self.p.spends:
                if not _in_range(d, s.start, s.end):
                    continue
                weight = s.weekdays[d.weekday()] / (sum(s.weekdays) / 7)
                lam = s.per_week / 7 * weight * s.month_mult.get(d.month, 1.0)
                for _ in range(int(self.rng.poisson(lam))):
                    self._one_spend(s, d)
            d += timedelta(days=1)

    def _one_spend(self, s, d: date) -> None:
        merchant_key = s.merchants[int(self.rng.integers(len(s.merchants)))]
        amount = float(np.exp(self.rng.normal(np.log(s.median), s.spread)))
        amount = max(s.min_amount, amount)
        if s.max_amount:
            amount = min(s.max_amount, amount)
        if s.round_to:
            amount = max(s.round_to, round(amount / s.round_to) * s.round_to)
        txn = self._add(merchant_key, self._time(d, s.hours), amount, s.direction, s.txn_type)
        if txn and s.refund_prob and self.rng.random() < s.refund_prob:
            refund_ts = txn.ts + timedelta(days=int(self.rng.integers(3, 15)),
                                           hours=int(self.rng.integers(0, 8)))
            self._add(merchant_key, refund_ts, amount, "in", "CARD_REFUND",
                      description=f"{txn.description} REFUND")

    def scheduled_and_annual(self) -> None:
        for sch in self.p.scheduled:
            for iso, amount in sch.items:
                d = date.fromisoformat(iso)
                self._add(sch.merchant, self._time(d, sch.hours), amount, sch.direction,
                          sch.txn_type)
        for a in self.p.annual:
            for y in range(self.start.year, self.end.year + 1):
                if self.rng.random() > a.prob:
                    continue
                d = date(y, a.month, int(self.rng.integers(1, 29)))
                amount = float(self.rng.uniform(*a.amount_range))
                self._add(a.merchant, self._time(d, a.hours), amount, "out", a.txn_type)

    def invoices(self) -> None:
        inv = self.p.invoices
        if inv is None:
            return
        probs = np.array(inv.count_probs) / sum(inv.count_probs)
        for y, m in _month_iter(self.start, self.end):
            count = int(self.rng.choice(len(probs), p=probs))
            if m in inv.quiet_months:
                count = max(0, count - 1)
            last = calendar.monthrange(y, m)[1]
            for _ in range(count):
                d = _shift_weekend(date(y, m, int(self.rng.integers(1, last + 1))), "next")
                amount = round(float(np.exp(self.rng.normal(np.log(inv.median), inv.spread))) / 50)
                txn = self._add(inv.clients[int(self.rng.integers(len(inv.clients)))],
                                self._time(d, (8, 17)), amount * 50.0, "in", "FASTER_PAYMENT_IN")
                if txn and inv.tax_pot_rate:
                    self._add("taxpot_out", txn.ts + timedelta(minutes=int(self.rng.integers(5, 90))),
                              round(txn.amount * inv.tax_pot_rate, 2), "out", "TRANSFER_OUT")

    # -- anomalies ---------------------------------------------------------
    def inject_anomalies(self) -> None:
        plan = self.p.anomalies

        for merchant_key, amount in plan.large_purchases:
            d = self._random_date(self.start + timedelta(days=120), self.end - timedelta(days=30))
            txn = self._add(merchant_key, self._time(d, (10, 19)), amount, "out", "CARD_PAYMENT")
            self._label(txn, "unusual_large_spend", f"One-off {MERCHANTS[merchant_key].name} purchase")

        if plan.new_subscription:
            merchant_key, amount = plan.new_subscription
            first = self._random_date(self.start + timedelta(days=150), self.end - timedelta(days=90))
            day = min(first.day, 28)
            first = first.replace(day=day)
            for i, (y, m) in enumerate(_month_iter(first, self.end)):
                txn = self._add(merchant_key, self._time(date(y, m, day), (0, 23)), amount, "out",
                                "CARD_PAYMENT")
                if i == 0:
                    self._label(txn, "new_subscription", "Free trial converted to a paid plan")

        for _ in range(plan.suspicious):
            d = self._random_date(self.start + timedelta(days=90), self.end - timedelta(days=10))
            merchant_key = _SUSPICIOUS_MERCHANTS[int(self.rng.integers(len(_SUSPICIOUS_MERCHANTS)))]
            amount = float(self.rng.uniform(45, 390))
            txn = self._add(merchant_key, self._time(d, (1, 4)), amount, "out", "CARD_PAYMENT")
            self._label(txn, "suspicious_card_spend", "Night-time card spend at an unknown merchant")

        cutoff = datetime.combine(self.start + timedelta(days=30), time())
        eligible = [t for t in self.txns
                    if t.amount < 0 and t.transaction_type == "CARD_PAYMENT"
                    and t.true_category in _DUPLICATE_CATEGORIES and t.ts >= cutoff]
        picks = self.rng.choice(len(eligible), size=min(plan.duplicates, len(eligible)),
                                replace=False)
        for idx in sorted(int(i) for i in picks):
            original = eligible[idx]
            copy_ts = original.ts + timedelta(minutes=int(self.rng.integers(2, 46)))
            txn = self._add(original.merchant_key, copy_ts, -original.amount, "out",
                            "CARD_PAYMENT", description=original.description)
            self._label(txn, "duplicate_charge", f"Duplicate of {original.transaction_id}")

    def run(self) -> tuple[list[Txn], list[dict]]:
        for r in self.p.recurring:
            self.recurring(r)
        self.variable_income()
        self.scheduled_and_annual()
        self.invoices()
        self.spends()
        self.inject_anomalies()
        return self.txns, self.anomalies


def generate(seed: int = DEFAULT_SEED, end: date = DEFAULT_END, months: int = DEFAULT_MONTHS,
             personas: tuple[Persona, ...] = PERSONAS) -> dict[str, pd.DataFrame]:
    """Generate all tables in memory. Same seed + window = identical output."""
    start, end = window_for(end, months)
    root = np.random.default_rng(seed)
    accounts, txn_rows, category_rows, anomaly_rows = [], [], [], []

    for persona in personas:
        rng = np.random.default_rng(root.integers(0, 2**32))
        txns, anomalies = _PersonaSimulator(persona, rng, start, end).run()
        txns.sort(key=lambda t: (t.ts, t.transaction_id))

        balance_pence = round(persona.opening_balance * 100)
        for t in txns:
            balance_pence += round(t.amount * 100)
            txn_rows.append({
                "transaction_id": t.transaction_id,
                "account_id": t.account_id,
                "transaction_ts": t.ts.strftime("%Y-%m-%d %H:%M:%S"),
                "description": t.description,
                "amount": round(t.amount, 2),
                "currency": "GBP",
                "transaction_type": t.transaction_type,
                "balance_after": balance_pence / 100,
            })
            category_rows.append({"transaction_id": t.transaction_id,
                                  "true_merchant": t.true_merchant,
                                  "true_category": t.true_category})
        anomaly_rows.extend(anomalies)
        accounts.append({
            "account_id": persona.account_id,
            "persona_id": persona.persona_id,
            "owner_name": persona.owner_name,
            "profile": persona.profile,
            "account_type": persona.account_type,
            "currency": "GBP",
            "opening_balance": persona.opening_balance,
            "opening_date": start.isoformat(),
        })

    return {
        "accounts": pd.DataFrame(accounts),
        "transactions": pd.DataFrame(txn_rows),
        "labels_categories": pd.DataFrame(category_rows),
        "labels_anomalies": pd.DataFrame(anomaly_rows).sort_values(
            ["account_id", "anomaly_type", "transaction_id"]).reset_index(drop=True),
    }


def write(tables: dict[str, pd.DataFrame], out_dir: Path, seed: int, end: date,
          months: int) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_csv(out_dir / f"{name}.csv", index=False, float_format="%.2f")
    start, _ = window_for(end, months)
    manifest = {
        "generator_version": GENERATOR_VERSION,
        "seed": seed,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "rows": {name: len(df) for name, df in tables.items()},
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return out_dir


def summarise(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Per-account sanity check: volumes, money in/out and balance range."""
    tx = tables["transactions"]
    accounts = tables["accounts"].set_index("account_id")
    rows = []
    for account_id, g in tx.groupby("account_id", sort=False):
        rows.append({
            "account": accounts.loc[account_id, "owner_name"],
            "transactions": len(g),
            "money_in": round(g.loc[g.amount > 0, "amount"].sum(), 2),
            "money_out": round(-g.loc[g.amount < 0, "amount"].sum(), 2),
            "opening": accounts.loc[account_id, "opening_balance"],
            "closing": g["balance_after"].iloc[-1],
            "lowest": g["balance_after"].min(),
            "anomalies": int((tables["labels_anomalies"]["account_id"] == account_id).sum()),
        })
    return pd.DataFrame(rows)
