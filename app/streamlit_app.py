"""Personal Finance AI Assistant - Streamlit app.

Run locally:   uv run streamlit run app/streamlit_app.py
Hosted demo:   Streamlit Community Cloud, reading the Parquet snapshot in app/demo_data
"""

from __future__ import annotations

import os
import sys
from datetime import timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:  # Streamlit Cloud runs the file without installing
    sys.path.insert(0, str(ROOT / "src"))

from pfa.ai.facts import compute_facts  # noqa: E402
from pfa.ai.insights import generate_insights  # noqa: E402
from pfa.ai.llm import llm_available  # noqa: E402
from pfa.ai.text_to_sql import ask  # noqa: E402
from pfa.config import get_settings  # noqa: E402
from pfa.warehouse import get_warehouse, read_table  # noqa: E402

st.set_page_config(page_title="Personal Finance AI Assistant", page_icon=":material/savings:",
                   layout="wide")

# Streamlit Cloud: secrets -> environment, so the same config code works everywhere.
try:
    for key in ("GEMINI_API_KEY", "GEMINI_MODEL", "PFA_BACKEND", "GCP_PROJECT_ID"):
        if key in st.secrets:
            os.environ.setdefault(key, str(st.secrets[key]))
except Exception:  # no secrets file locally - fine
    pass


@st.cache_resource
def warehouse():
    return get_warehouse()


@st.cache_data(ttl=600)
def accounts() -> pd.DataFrame:
    return read_table(warehouse(), "dim_account").sort_values("owner_name")


@st.cache_data(ttl=600)
def account_data(account_id: str) -> dict[str, pd.DataFrame]:
    wh = warehouse()
    data = {t: read_table(wh, t, account_id) for t in (
        "fct_daily_balance", "fct_monthly_spend", "fct_recurring_payments", "fct_anomaly_flags")}
    for df in data.values():
        for col in df.columns:
            if col.endswith("_date") or col in ("date_day", "month_start"):
                df[col] = pd.to_datetime(df[col])
    return data


@st.cache_data(ttl=600)
def facts_for(account_id: str):
    return compute_facts(warehouse(), account_id)


def gbp(x: float) -> str:
    return f"-£{abs(x):,.0f}" if x < 0 else f"£{x:,.0f}"


# ----------------------------------------------------------------------------- sidebar
accs = accounts()
with st.sidebar:
    st.title("Personal Finance AI")
    labels = {r.account_id: f"{r.owner_name} - {r.account_type}" for r in accs.itertuples()}
    account_id = st.selectbox("Account", list(labels), format_func=labels.get)
    profile = accs.set_index("account_id").loc[account_id, "profile"]
    st.caption(profile)
    st.divider()
    settings = get_settings()
    st.caption(f"Data: **{settings.backend}** · AI: "
               f"**{'Gemini' if llm_available() else 'offline templates'}**")
    st.caption("Synthetic demo data - no real person or bank account. "
               "Budgeting help only, not financial advice.")

data = account_data(account_id)
facts = facts_for(account_id)
balance = data["fct_daily_balance"].sort_values("date_day")
as_of = facts.as_of

st.header(f"{facts.owner_name}'s money")
st.caption(f"As of {as_of:%A %d %B %Y}")

# ----------------------------------------------------------------------------- metrics
low = next((f for f in facts.facts if f.key == "projected_low_balance"), None)
spend_30 = balance[balance.date_day > pd.Timestamp(as_of - timedelta(days=30))].spend_amount.sum()
spend_prev = balance[(balance.date_day <= pd.Timestamp(as_of - timedelta(days=30)))
                     & (balance.date_day > pd.Timestamp(as_of - timedelta(days=120)))
                     ].spend_amount.sum() / 3
recurring = data["fct_recurring_payments"]
active = recurring[recurring.is_active.astype(bool)]

c1, c2 = st.columns(2)  # two rows of two, so the figures fit on narrow screens
c3, c4 = st.columns(2)
c1.metric("Balance now", gbp(facts.current_balance), border=True)
if low:
    c2.metric(low.title, gbp(low.numbers[0]), border=True,
              delta="needs attention" if low.severity == "act" else None, delta_color="inverse")
c3.metric("Spent in the last 30 days", gbp(float(spend_30)),
          delta=f"{gbp(float(spend_30 - spend_prev))} vs usual", delta_color="inverse",
          border=True)
c4.metric(f"Regular payments ({len(active)})",
          f"{gbp(float(active.latest_amount.astype(float).sum()))}/mo", border=True)

overview, alerts, subs, insights_tab, ask_tab = st.tabs(
    ["Overview", "Alerts", "Bills & subscriptions", "Insights", "Ask your money"])

# ----------------------------------------------------------------------------- overview
with overview:
    recent = balance[balance.date_day > pd.Timestamp(as_of - timedelta(days=180))]
    history = pd.DataFrame({"date": recent.date_day, "balance": recent.closing_balance.astype(float),
                            "series": "Actual"})
    projection = facts.projection.assign(date=lambda d: pd.to_datetime(d.date), series="Projected")
    chart_df = pd.concat([history, projection[["date", "balance", "series"]]])
    chart = (alt.Chart(chart_df).mark_line(strokeWidth=2).encode(
        x=alt.X("date:T", title=None),
        y=alt.Y("balance:Q", title="Balance (£)"),
        color=alt.Color("series:N", title=None,
                        scale=alt.Scale(domain=["Actual", "Projected"], range=["#2563eb", "#f59e0b"])),
        strokeDash=alt.StrokeDash("series:N", legend=None,
                                  scale=alt.Scale(domain=["Actual", "Projected"],
                                                  range=[[1, 0], [6, 4]])),
        tooltip=[alt.Tooltip("date:T"), alt.Tooltip("balance:Q", format=",.2f")],
    ) + alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#9ca3af").encode(y="y:Q"))
    st.subheader("Balance: last 6 months and the road to payday")
    st.altair_chart(chart, width="stretch")
    if low:
        st.info(low.detail)

    st.subheader("This month vs your 3-month average")
    monthly = data["fct_monthly_spend"]
    this_month = pd.Timestamp(as_of.replace(day=1))
    current = monthly[monthly.month_start == this_month].groupby("category").spend_amount.sum()
    prior = monthly[(monthly.month_start < this_month)
                    & (monthly.month_start >= this_month - pd.DateOffset(months=3))]
    average = prior.groupby("category").spend_amount.sum() / 3
    compare = (pd.DataFrame({"This month": current, "3-month average": average}).fillna(0)
               .astype(float).sort_values("3-month average", ascending=False).head(10))
    long = compare.reset_index(names="category").melt("category", var_name="period",
                                                      value_name="spend")
    bars = alt.Chart(long).mark_bar().encode(
        y=alt.Y("category:N", sort=list(compare.index), title=None),
        x=alt.X("spend:Q", title="£"),
        yOffset="period:N",
        color=alt.Color("period:N", title=None,
                        scale=alt.Scale(domain=["This month", "3-month average"],
                                        range=["#2563eb", "#cbd5e1"])),
        tooltip=["category", "period", alt.Tooltip("spend:Q", format=",.2f")])
    st.altair_chart(bars, width="stretch")

# ----------------------------------------------------------------------------- alerts
with alerts:
    flags = data["fct_anomaly_flags"]
    recent_flags = flags[flags.anomaly_type != "recurring_price_change"].sort_values(
        "transaction_date", ascending=False)
    price_changes = flags[flags.anomaly_type == "recurring_price_change"].sort_values(
        "transaction_date", ascending=False)
    st.caption("Rules in dbt flag duplicates, new subscriptions, unusual or suspicious spends "
               "and price changes. Each one has a plain-English reason.")
    if recent_flags.empty:
        st.success("Nothing unusual found.")
    for row in recent_flags.head(12).itertuples():
        icon = ":material/error:" if row.severity == "high" else ":material/warning:"
        with st.container(border=True):
            st.markdown(f"{icon} **{row.anomaly_type.replace('_', ' ').capitalize()}** · "
                        f"{row.transaction_date:%d %b %Y}")
            st.write(row.reason)
    with st.expander(f"Price changes on regular payments ({len(price_changes)})"):
        st.dataframe(price_changes[["transaction_date", "merchant_name", "reason"]],
                     hide_index=True, width="stretch")

# ----------------------------------------------------------------------------- subscriptions
with subs:
    table = recurring.sort_values("annualised_cost", ascending=False)[[
        "merchant_name", "category", "cadence", "latest_amount", "previous_amount",
        "annualised_cost", "next_expected_date", "is_active"]]
    st.metric("Yearly cost of active regular payments",
              gbp(float(active.annualised_cost.astype(float).sum())))
    st.dataframe(table, hide_index=True, width="stretch", column_config={
        "merchant_name": "Paid to", "category": "Category", "cadence": "How often",
        "latest_amount": st.column_config.NumberColumn("Latest", format="£%.2f"),
        "previous_amount": st.column_config.NumberColumn("Before", format="£%.2f"),
        "annualised_cost": st.column_config.NumberColumn("Per year", format="£%.0f"),
        "next_expected_date": st.column_config.DateColumn("Next (est.)"),
        "is_active": "Active",
    })
    st.caption("Detected from payment history alone - no merchant list needed.")

# ----------------------------------------------------------------------------- insights
with insights_tab:
    st.caption("Numbers are calculated by the pipeline; Gemini only explains them. Any "
               "insight quoting a £ amount that isn't in the facts is rejected.")
    use_llm = llm_available() and st.toggle("Use Gemini", value=True)
    if st.button("Generate insights", type="primary"):
        with st.spinner("Thinking it through..."):
            result = generate_insights(warehouse(), account_id, use_llm=use_llm)
        st.caption(f"Source: {result.source}. {result.note}")
        for insight in result.insights:
            with st.container(border=True):
                st.markdown(f"**{insight.title}** · {insight.priority} priority")
                st.write(insight.message)
                st.markdown(f":material/arrow_forward: {insight.action}")
                if insight.monthly_saving_gbp:
                    st.caption(f"Potential saving: £{insight.monthly_saving_gbp:,.2f} a month")
        if result.rejected:
            with st.expander(f"Rejected by the guardrail ({len(result.rejected)})"):
                for insight, why in result.rejected:
                    st.write(f"**{insight.title}** - {why}")
    with st.expander("The facts behind the insights"):
        st.dataframe(pd.DataFrame([f.as_dict() for f in facts.facts])[
            ["severity", "title", "detail"]], hide_index=True, width="stretch")

# ----------------------------------------------------------------------------- ask
with ask_tab:
    if not llm_available():
        st.warning("Add a free GEMINI_API_KEY (Google AI Studio) to .env or Streamlit secrets "
                   "to ask questions.")
    examples = ["How much did I spend on takeaways last month?",
                "What are my three biggest regular payments?",
                "Which month this year did I spend the most?"]
    cols = st.columns(len(examples))
    for col, example in zip(cols, examples, strict=True):
        if col.button(example, width="stretch"):
            st.session_state["question"] = example
    question = st.text_input("Ask about this account", key="question",
                             placeholder="e.g. How much did I spend at Tesco in August?")
    if question and llm_available():
        with st.spinner("Writing and checking the query..."):
            answer = ask(warehouse(), question, account_id=account_id)
        if answer.error:
            st.error(answer.error)
        else:
            if answer.headline:
                st.metric("Answer", answer.headline)
            st.write(answer.explanation)
            if answer.data is not None and answer.headline is None:
                st.dataframe(answer.data, hide_index=True, width="stretch")
        if answer.sql:
            with st.expander("SQL that ran (read-only, guarded)"):
                st.code(answer.sql, language="sql")
