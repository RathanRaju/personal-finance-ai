# Setup guide: local, BigQuery, Cloud Storage, Gemini and the demo

Do the steps in order; each one works on its own, so you can stop after any of them.
Everything is free. Only step 1b needs a card, for Google's free trial, which never
charges you unless you choose to upgrade.

| Step | What you get | Cost |
|---|---|---|
| 0. Local only | The whole pipeline on DuckDB, the app, all reports | £0, no account |
| 1. BigQuery | The same dbt models running on BigQuery, plus TimesFM / ARIMA_PLUS forecasts | £0 (sandbox, no card) |
| 1b. Cloud Storage landing zone | Raw files land in a bucket before BigQuery loads them | £0 on the free trial (card needed) |
| 2. Gemini API key | LLM categorisation, written insights, Ask-your-money | £0 on the free tier |
| 3. Streamlit Community Cloud | A public demo link for your CV | £0 |

---

## 0. Local (DuckDB)

```bash
uv sync
uv run pfa pipeline
uv run streamlit run app/streamlit_app.py
```

## 1. BigQuery

1. Open <https://console.cloud.google.com/bigquery> with your Google account and accept
   the terms. Create a project when asked (e.g. `pfa-project`) and copy its
   **project ID** (it may have numbers on the end).
   - No card: you get the BigQuery **sandbox** (a banner says so). Everything except
     step 1b works.
   - With the free trial (step 1b): start it first at
     <https://console.cloud.google.com/freetrial>, then create the project so it is
     linked to the trial's billing account. Sandbox limits below then don't apply.
2. Install the Google Cloud CLI: <https://cloud.google.com/sdk/docs/install>
   (Windows installer, or `brew install --cask gcloud-cli` on macOS).
3. Log in so Python and dbt can use your account:

   ```bash
   gcloud auth application-default login
   gcloud config set project YOUR_PROJECT_ID
   gcloud auth application-default set-quota-project YOUR_PROJECT_ID
   ```

4. Copy `.env.example` to `.env` and set:

   ```
   GCP_PROJECT_ID=YOUR_PROJECT_ID
   BQ_LOCATION=europe-west2
   ```

5. Run the pipeline on BigQuery, then the cloud forecasts:

   ```bash
   uv run pfa pipeline --target bigquery
   uv run pfa forecast --engine bigquery
   ```

   You now have `pfa_raw`, `pfa_eval`, `pfa_staging`, `pfa_intermediate`, `pfa_seeds`,
   `pfa_marts` and `pfa_ml` datasets in the console.

## 1b. Cloud Storage landing zone (free trial)

Real pipelines rarely load files straight into a warehouse: files land in object
storage first, then get loaded. With `GCS_BUCKET` set, `pfa load --target bigquery`
(and `pfa pipeline --target bigquery`) does exactly that:

```text
gs://YOUR_PROJECT_ID-pfa-landing/
  raw/source=synthetic/load_date=2026-12-06/accounts.csv
  raw/source=synthetic/load_date=2026-12-06/transactions.csv
  eval/source=synthetic/load_date=2026-12-06/labels_*.csv     <- ground truth, kept apart
```

BigQuery then loads each table from its `gs://` URI. The bucket is created for you:
private (public access prevention on), uniform access, in the same region as the
datasets (`europe-west2`), and with a lifecycle rule that deletes files after 30 days.

1. Start the free trial at <https://console.cloud.google.com/freetrial> and make sure
   your project uses the trial's billing account (Billing > Linked projects). You are
   not charged unless you click **Activate full account** - don't.
2. Add to `.env`:

   ```
   GCS_BUCKET=YOUR_PROJECT_ID-pfa-landing
   ```

3. Run `uv run pfa pipeline --target bigquery` again. The first line of the load step
   says `landed 4 files in gs://...`. Check the files under **Cloud Storage > Buckets**.

The trial lasts 90 days. After that the project stops; the public demo is unaffected
because it reads the snapshot in `app/demo_data`. To keep going without billing,
empty `GCS_BUCKET` and the loader goes straight to BigQuery again.

### Sandbox rules this project already works around

| Sandbox limit | What the project does |
|---|---|
| No DML (`INSERT`, `UPDATE`, `MERGE`) | Loads use load jobs; every dbt model is a full rebuild (no incremental models). |
| Tables expire after 60 days | Everything is code: `uv run pfa pipeline --target bigquery` rebuilds it all in about a minute. |
| Partitions also expire after 60 days | Partitioning is **off** (`use_partitioning: false` in `dbt_project.yml`). With it on, a table partitioned by transaction date would lose every partition older than 60 days immediately. Turn it on only after leaving the sandbox. |
| 1 TB of queries / 10 GB storage a month | The data is a few MB, and every query has a 1 GB cap (`maximum_bytes_billed`). |

If a BigQuery ML feature is ever refused in the sandbox, the local baselines still run
and the rest of the project is unaffected.

## 2. Gemini API key (free tier)

1. Go to <https://aistudio.google.com>, choose **Get API key**, and create the key in a
   **new project with no billing attached** - that keeps it on the free tier. Don't
   create it in your free-trial project: a key there is billed (from your trial credit).
2. Add it to `.env`: `GEMINI_API_KEY=...`
3. Try each AI feature:

   ```bash
   uv run pfa categorise-merchants          # fills dbt/seeds/merchant_llm_cache.csv
   uv run pfa dbt build                     # applies the new categories
   uv run pfa evaluate                      # coverage should jump from ~92% to ~100%
   uv run pfa export-snapshot               # refresh the app's demo data
   uv run pfa insights --account acc_priya_current
   uv run pfa ask "How much did I spend on takeaways in August 2026?" --account acc_priya_current
   uv run pfa eval-sql                      # accuracy on the 10-question test set
   ```

The free tier is rate-limited (a few requests a minute) and Google may use free-tier
prompts to improve its models. That is fine for synthetic data; never send a real bank
statement through it.

## 3. Public demo on Streamlit Community Cloud

1. Push the repo to a **public** GitHub repository (the snapshot in `app/demo_data` is
   committed, so the app needs no warehouse).
2. Go to <https://share.streamlit.io>, choose **Create app**, pick the repo, branch
   `main` and file `app/streamlit_app.py`.
3. In **Advanced settings**, choose Python 3.12 and paste into **Secrets**:

   ```toml
   PFA_BACKEND = "snapshot"
   GEMINI_API_KEY = "your-free-key"
   ```

4. Deploy, then put the link at the top of the README and on your CV.

Free apps sleep after a period without visitors; the first visit wakes them in a few
seconds.
