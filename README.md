# Personal Finance AI Assistant

**An AI assistant that looks ahead, not just back.** Most banking apps tell you what you
spent. This one projects your balance to the next payday, flags duplicate charges,
price rises and suspicious payments with a plain-English reason, and answers questions
like *"how much did I spend on takeaways in August?"* - with every number computed by
SQL and only the wording written by Gemini.

Built on Google Cloud (Cloud Storage, BigQuery, BigQuery ML with TimesFM and
ARIMA_PLUS), dbt, Gemini and Streamlit. Runs end to end for **£0**: locally on DuckDB,
in the BigQuery sandbox with no card, or with a Cloud Storage landing zone on the
free trial.

> **Live demo:** [personal-finance-ai-rathan.streamlit.app](https://personal-finance-ai-rathan.streamlit.app) · Synthetic data only · Budgeting help, not financial advice

---

## What it does

| | A typical banking app | This assistant |
|---|---|---|
| Balance | What you have now | Where it will be on each day until payday, after known bills and usual spending |
| Bills & subscriptions | A list of direct debits | Recurring payments detected from history alone, annual cost, next due date, price rises flagged |
| Alerts | Low-balance warning | Duplicate charges, new subscriptions, unusual and night-time spends, each with a reason |
| Categories | Fixed merchant list | Rules first, then Gemini for unknown merchants - cached so each is classified once |
| Questions | Search by merchant | Ask in English; Gemini writes SQL that is parsed, allow-listed and capped before it runs |

## Architecture

```mermaid
flowchart LR
    A[Synthetic UK bank data<br/>+ ground-truth labels] --> L[Cloud Storage<br/>landing zone]
    L --> B[(Raw tables<br/>BigQuery or DuckDB)]
    B --> C[dbt<br/>staging → intermediate → marts<br/>57 tests]
    C --> D[Forecasting<br/>baselines · TimesFM · ARIMA_PLUS]
    C --> E[Anomaly rules in SQL<br/>+ Isolation Forest]
    C --> F[Facts computed in SQL/pandas]
    F --> G[Gemini explains facts<br/>£-amount guardrail]
    C --> H[Ask-your-money<br/>text-to-SQL + sqlglot guard]
    D & E & G & H --> I[Streamlit app]
    A -. labels only .-> J[Evaluation reports]
    E -. scored .-> J
```

## Results

Measured on the synthetic dataset (4 personas, 24 months, 6,782 transactions) against
ground-truth labels the models never see. Full reports are in [`reports/`](reports/).

| What | Result | Notes |
|---|---|---|
| Categorisation | **100% coverage, 99.6% accurate** | Rules handle 92.4% of transactions (100% accurate); Gemini categorises the remaining local merchants at 95.3% accuracy, cached so each merchant is asked about once |
| Anomaly rules (SQL in dbt) | **81.2% precision, 100% recall** on 56 injected anomalies | The rules were written alongside the generator, so the useful part is the false-positive list: holidays and insurance renewals, which is where context and explanation matter |
| Isolation Forest (Python) | 23.2% precision and recall (top-k) | Unsupervised baseline - it finds "unusual", not "wrong"; combining it with the rules is next |
| Weekly spend forecast | **TimesFM best weekly error (£107.93/week)**; 12-week total off by **13.2%** (TimesFM) and **10.2%** (ARIMA_PLUS) vs 20.6% for the best baseline | Backtest on the last 12 complete weeks, BigQuery ML vs five simple baselines ([report](reports/forecast_backtest_bigquery.md)) |
| Balance reconciliation | 0 breaks | dbt test: the rebuilt end-of-day balance equals the bank's reported balance on every day |
| Data quality | 57 dbt tests pass on DuckDB and BigQuery; 46 Python unit tests | CI runs the whole pipeline on every push |
| Ask-your-money | Full run pending ([report](reports/ask_your_money_eval.md)) | 10 questions scored against hand-written reference SQL. The first run hit the free tier's daily request limit after 2 questions (both correct) |

### Running on Google Cloud

`uv run pfa pipeline --target bigquery` lands the raw CSVs in a Cloud Storage bucket
(`raw/` and `eval/` zones, dated `load_date=` folders), loads them into BigQuery,
builds the dbt models and tests there, and `uv run pfa forecast --engine bigquery`
trains ARIMA_PLUS and calls TimesFM (`AI.FORECAST`) in BigQuery ML. Setup takes about
20 minutes: [docs/no-card-setup.md](docs/no-card-setup.md).

## Quick start (free, about 5 minutes)

Needs [uv](https://docs.astral.sh/uv/) (it installs Python for you).

**Windows (PowerShell)**

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
cd personal-finance-ai
uv sync
uv run pfa pipeline
uv run streamlit run app/streamlit_app.py
```

**macOS / Linux**

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
cd personal-finance-ai
uv sync
uv run pfa pipeline
uv run streamlit run app/streamlit_app.py
```

`pfa pipeline` generates 24 months of data for four personas, loads it into DuckDB,
runs `dbt build` (models + tests), writes the evaluation and forecast reports, and
exports the snapshot the app reads.

Next: move it to BigQuery and Cloud Storage, add a free Gemini key and publish the
demo - step by step in **[docs/no-card-setup.md](docs/no-card-setup.md)**.

## Commands

```text
uv run pfa pipeline [--target bigquery] [--with-ml]   everything, end to end
uv run pfa generate                                   synthetic CSVs + labels
uv run pfa load --target duckdb|bigquery              load CSVs
uv run pfa dbt build [--target local|sandbox]         any dbt command
uv run pfa evaluate [--with-ml]                       categorisation + anomaly scores
uv run pfa forecast [--engine bigquery]               forecast backtest
uv run pfa categorise-merchants                       Gemini -> cached seed
uv run pfa insights --account acc_priya_current       plain-English insights
uv run pfa ask "question" --account acc_james_joint   Ask-your-money
uv run pfa eval-sql                                   score the text-to-SQL feature
uv run pytest -q                                      tests (no keys or warehouse needed)
```

## The data

Four fictional UK personas, 24 months (Oct 2024 - Sep 2026), about 6,800 transactions:

| Persona | Pattern that makes it interesting |
|---|---|
| Priya, Manchester | Steady salary, rent, the usual mid-contract price rises |
| James & Sam, Leeds | Two salaries, 4-weekly Child Benefit, a mortgage that re-fixes higher in 2026 |
| Aisha, Bristol | Termly student-loan lump sums, variable wages, overdraft dips, a graduate job at the end |
| Tom, London | Irregular freelance invoices, a tax pot, large self-assessment payments |

The raw export looks like a real bank CSV: messy descriptors (`AMZN MKTP UK*2K4LT8RT`),
signed amounts, a running balance - and no categories. Ground-truth categories and
56 injected anomalies are written to separate label files that only the evaluation
reads.

## Data model (marts)

```mermaid
erDiagram
    dim_account ||--o{ fct_transactions : has
    dim_merchant ||--o{ fct_transactions : "paid to"
    dim_category ||--o{ fct_transactions : classifies
    dim_date ||--o{ fct_daily_balance : "one row per day"
    dim_account ||--o{ fct_daily_balance : has
    dim_account ||--o{ fct_weekly_spend : has
    dim_account ||--o{ fct_monthly_spend : has
    dim_account ||--o{ fct_recurring_payments : has
    fct_transactions ||--o{ fct_anomaly_flags : "flagged by rules"
```

Run `uv run pfa dbt docs generate` then `uv run pfa dbt docs serve` for full lineage
and column docs.

## Design decisions

- **SQL computes, the LLM explains.** Every figure is calculated before Gemini sees it.
  Insights quoting a £ amount that isn't in the facts are rejected, and the app falls
  back to template wording - so it never shows a made-up number.
- **Don't forecast what you already know.** Rent, bills and subscriptions are scheduled
  from `fct_recurring_payments`; models only forecast the discretionary remainder.
- **Safety in code, not prompts.** Text-to-SQL output is parsed with sqlglot: one
  `SELECT`, allow-listed marts only, no table functions, forced `LIMIT`, BigQuery dry
  run plus `maximum_bytes_billed`. Raw data and labels are unreachable.
- **Labels never touch models.** Ground truth lives in `pfa_eval`, which dbt never reads.
- **Lake, then warehouse.** Raw files land in Cloud Storage under dated
  `load_date=` folders (a replayable history of every load), with ground truth in a
  separate `eval/` zone; BigQuery loads from there. The bucket is private, regional
  and auto-expires files after 30 days.
- **Built for the free tier.** Works in the no-card sandbox too: no DML, full
  rebuilds, partitioning off until you leave the sandbox, per-query byte caps, LLM
  answers cached in git.
- **One codebase, two warehouses.** The same dbt models run on DuckDB and BigQuery via
  a few dispatched macros (`dbt/macros/cross_db.sql`).

## Project structure

```text
src/pfa/
  data_gen/        personas, merchant catalogue, generator with injected anomalies
  ingestion/       land CSVs in Cloud Storage, load into BigQuery (or DuckDB)
  ml/              evaluation, forecast backtests, Isolation Forest, BigQuery ML SQL
  ai/              facts, Gemini insights + guardrail, text-to-SQL, categorisation
  warehouse.py     DuckDB / BigQuery / Parquet-snapshot access
  cli.py           the `pfa` command
dbt/               sources, staging, intermediate, marts, seeds, tests, macros
app/               Streamlit app + demo_data snapshot
tests/             unit tests with stub LLMs
docs/              setup guide (local, BigQuery, Cloud Storage, Gemini, demo)
reports/           evaluation and forecast reports
```

## Roadmap

- [x] Synthetic data generator with ground truth
- [x] Loader (DuckDB, BigQuery, Cloud Storage landing zone)
- [x] dbt star schema, 57 tests, balance reconciliation
- [x] Rule-based anomaly flags with reasons + evaluation
- [x] Forecast backtest framework and five baselines
- [x] Facts, guarded Gemini insights, text-to-SQL with a SQL guard
- [x] Streamlit app (works on DuckDB, BigQuery or a Parquet snapshot)
- [x] Gemini categorisation of unknown merchants, cached in git (100% coverage)
- [x] TimesFM and ARIMA_PLUS compared with the baselines in BigQuery
- [x] Cloud Storage landing zone in front of BigQuery
- [x] Public demo on Streamlit Community Cloud
- [ ] Combine rules + model for anomaly detection
- [ ] Grow the Ask-your-money test set to 30 questions, including ones it should refuse
- [ ] Record a 2-minute walkthrough and write it up on LinkedIn

## Privacy and disclaimer

All people, employers, landlords and clients are fictional and all data is synthetic.
Never commit or send real bank statements through the free Gemini tier. The AI features
use Gemini's free tier, which allows a limited number of requests per day; when that
runs out, the app says so and falls back to its template wording. This is a
budgeting tool and portfolio project, not regulated financial advice.

MIT licence.
