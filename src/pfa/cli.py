"""`pfa` command line: one entry point for every step of the pipeline.

    pfa pipeline                 generate -> load -> dbt build -> evaluate -> snapshot (local, free)
    pfa generate                 write synthetic bank CSVs + ground-truth labels
    pfa load --target duckdb     load CSVs into DuckDB (or --target bigquery for the sandbox)
    pfa dbt build                run any dbt command from the right folder
    pfa evaluate                 score categorisation + anomaly flags against the labels
    pfa forecast                 backtest weekly-spend forecasts (local baselines or BigQuery)
    pfa categorise-merchants     ask Gemini about merchants the rules don't know (cached)
    pfa insights --account ID    plain-English insights for one account
    pfa ask "question"           Ask-your-money: question -> guarded SQL -> answer
    pfa export-snapshot          write marts to app/demo_data for the hosted demo
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

from .config import DATA_DIR, DBT_DIR, REPORTS_DIR, get_settings


def _cmd_generate(args: argparse.Namespace) -> None:
    from .data_gen import generate, summarise, write

    tables = generate(seed=args.seed, end=date.fromisoformat(args.end_date), months=args.months)
    out = write(tables, Path(args.out), args.seed, date.fromisoformat(args.end_date), args.months)
    print(f"Wrote synthetic data to {out}")
    print(summarise(tables).to_string(index=False))


def _cmd_load(args: argparse.Namespace) -> None:
    from .ingestion.load import load_bigquery, load_duckdb

    counts = load_bigquery(Path(args.data_dir)) if args.target == "bigquery" else load_duckdb(
        Path(args.data_dir))
    for table, rows in counts.items():
        print(f"  {table:<45} {rows:>7,} rows")


def _run_dbt(dbt_args: list[str], target: str | None = None) -> int:
    env = os.environ.copy()
    if target:
        env["DBT_TARGET"] = target
    dbt = Path(sys.executable).with_name("dbt.exe" if os.name == "nt" else "dbt")
    command = [str(dbt) if dbt.exists() else "dbt", *dbt_args]
    print(f"$ (cd dbt && {' '.join(['dbt', *dbt_args])})")
    return subprocess.call(command, cwd=DBT_DIR, env=env)


def _cmd_dbt(args: argparse.Namespace) -> None:
    sys.exit(_run_dbt(args.dbt_args, args.target))


def _cmd_evaluate(args: argparse.Namespace) -> None:
    from .ml.evaluate import run_evaluation

    report = run_evaluation(with_ml=args.with_ml)
    print(report)


def _cmd_forecast(args: argparse.Namespace) -> None:
    from .ml.forecast import run_backtest

    print(run_backtest(engine=args.engine, horizon=args.horizon))


def _cmd_categorise(args: argparse.Namespace) -> None:
    from .ai.categorise import categorise_unknown_merchants

    added = categorise_unknown_merchants(limit=args.limit)
    print(f"Added {added} merchants to dbt/seeds/merchant_llm_cache.csv. "
          "Run `pfa dbt build` to apply them.")


def _cmd_insights(args: argparse.Namespace) -> None:
    from .ai.insights import generate_insights
    from .warehouse import get_warehouse

    result = generate_insights(get_warehouse(), args.account, use_llm=not args.offline)
    print(result.to_markdown())


def _cmd_ask(args: argparse.Namespace) -> None:
    from .ai.text_to_sql import ask
    from .warehouse import get_warehouse

    answer = ask(get_warehouse(), args.question, account_id=args.account)
    print(answer.to_markdown())


def _cmd_eval_sql(args: argparse.Namespace) -> None:
    from datetime import datetime

    from .ai.text_to_sql import run_eval_set
    from .warehouse import get_warehouse

    result = run_eval_set(get_warehouse())
    print(result)
    if result.startswith("Ask-your-money accuracy"):
        REPORTS_DIR.mkdir(exist_ok=True)
        report = (f"# Ask-your-money evaluation\n\nGenerated {datetime.now():%Y-%m-%d %H:%M}. "
                  "Each question's answer is compared with a hand-written reference query "
                  "(within 1%).\n\n" + result + "\n")
        (REPORTS_DIR / "ask_your_money_eval.md").write_text(report, encoding="utf-8")
        print(f"\nSaved to {REPORTS_DIR / 'ask_your_money_eval.md'}")


def _cmd_snapshot(args: argparse.Namespace) -> None:
    from .warehouse import export_snapshot

    for path in export_snapshot():
        print(f"  wrote {path}")


def _cmd_pipeline(args: argparse.Namespace) -> None:
    """The whole local pipeline, end to end, with no cloud account needed."""
    from .data_gen import generate, summarise, write
    from .ingestion.load import load_bigquery, load_duckdb

    end = date.fromisoformat(args.end_date)
    print("1/5  Generating synthetic data")
    tables = generate(seed=args.seed, end=end, months=args.months)
    write(tables, DATA_DIR, args.seed, end, args.months)
    print(summarise(tables).to_string(index=False))

    print(f"\n2/5  Loading into {args.target}")
    if args.target == "bigquery":
        load_bigquery()
    else:
        load_duckdb()

    print("\n3/5  dbt build (seeds, models, tests)")
    dbt_target = "sandbox" if args.target == "bigquery" else "local"
    if _run_dbt(["build"], dbt_target) != 0:
        sys.exit("dbt build failed - see output above.")

    if args.target == "bigquery":
        os.environ["PFA_BACKEND"] = "bigquery"
    print("\n4/5  Evaluating against ground truth")
    _cmd_evaluate(argparse.Namespace(with_ml=args.with_ml))
    print(_forecast_summary(args.target))

    if args.target == "duckdb":
        print("\n5/5  Exporting the demo snapshot for the app")
        _cmd_snapshot(args)
    print(f"\nDone. Reports are in {REPORTS_DIR}. Start the app with: "
          "uv run streamlit run app/streamlit_app.py")


def _forecast_summary(target: str) -> str:
    from .ml.forecast import run_backtest

    return run_backtest(engine="local")


def build_parser() -> argparse.ArgumentParser:
    from .data_gen import DEFAULT_END, DEFAULT_MONTHS, DEFAULT_SEED

    parser = argparse.ArgumentParser(prog="pfa", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    def data_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--seed", type=int, default=DEFAULT_SEED)
        p.add_argument("--end-date", default=DEFAULT_END.isoformat())
        p.add_argument("--months", type=int, default=DEFAULT_MONTHS)

    p = sub.add_parser("generate", help="Write synthetic bank CSVs and labels")
    data_args(p)
    p.add_argument("--out", default=str(DATA_DIR))
    p.set_defaults(func=_cmd_generate)

    p = sub.add_parser("load", help="Load CSVs into DuckDB or the BigQuery sandbox")
    p.add_argument("--target", choices=["duckdb", "bigquery"], default="duckdb")
    p.add_argument("--data-dir", default=str(DATA_DIR))
    p.set_defaults(func=_cmd_load)

    p = sub.add_parser("dbt", help="Run a dbt command, e.g. `pfa dbt build`")
    p.add_argument("--target", choices=["local", "sandbox"], default=None)
    p.add_argument("dbt_args", nargs=argparse.REMAINDER)
    p.set_defaults(func=_cmd_dbt)

    p = sub.add_parser("evaluate", help="Score categorisation and anomaly flags")
    p.add_argument("--with-ml", action="store_true", help="Also score an Isolation Forest")
    p.set_defaults(func=_cmd_evaluate)

    p = sub.add_parser("forecast", help="Backtest weekly spend forecasts")
    p.add_argument("--engine", choices=["local", "bigquery"], default="local")
    p.add_argument("--horizon", type=int, default=12)
    p.set_defaults(func=_cmd_forecast)

    p = sub.add_parser("categorise-merchants", help="Ask Gemini to categorise unknown merchants")
    p.add_argument("--limit", type=int, default=50)
    p.set_defaults(func=_cmd_categorise)

    p = sub.add_parser("insights", help="Plain-English insights for one account")
    p.add_argument("--account", required=True)
    p.add_argument("--offline", action="store_true", help="Templates only, no Gemini call")
    p.set_defaults(func=_cmd_insights)

    p = sub.add_parser("ask", help="Ask a question about the data")
    p.add_argument("question")
    p.add_argument("--account", default=None)
    p.set_defaults(func=_cmd_ask)

    p = sub.add_parser("eval-sql", help="Score the Ask-your-money chat on the question set")
    p.set_defaults(func=_cmd_eval_sql)

    p = sub.add_parser("export-snapshot", help="Write marts to app/demo_data as Parquet")
    p.set_defaults(func=_cmd_snapshot)

    p = sub.add_parser("pipeline", help="Run everything end to end")
    data_args(p)
    p.add_argument("--target", choices=["duckdb", "bigquery"], default="duckdb")
    p.add_argument("--with-ml", action="store_true")
    p.set_defaults(func=_cmd_pipeline)
    return parser


def main(argv: list[str] | None = None) -> None:
    from .config import SetupError

    args = build_parser().parse_args(argv)
    get_settings()  # loads .env early
    try:
        args.func(args)
    except SetupError as exc:
        sys.exit(f"\nSetup problem: {exc}")


if __name__ == "__main__":
    main()
