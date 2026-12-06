"""Ask-your-money: a question in English -> one guarded SQL query -> an answer.

The safety comes from code, not from the prompt:

1. Gemini sees only the marts and their dbt descriptions (dbt/models/marts/_marts.yml).
2. The SQL is parsed with sqlglot and rejected unless it is a single read-only
   SELECT over allow-listed tables - no DDL/DML, no table functions such as
   read_csv(), no raw data, no ground-truth labels.
3. Table names are re-qualified by us, a LIMIT is enforced, and on BigQuery every
   query runs with ``maximum_bytes_billed`` (after a dry run) so it can't cost money.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import sqlglot
import yaml
from pydantic import BaseModel, Field
from sqlglot import exp

from ..config import DBT_DIR, MARTS_DATASET
from ..warehouse import MART_TABLES, Warehouse
from .llm import LLMUnavailable, QuotaExhausted, generate_json

ALLOWED_TABLES = frozenset(MART_TABLES)
MAX_ROWS = 200
_BLOCKED_FUNCTIONS = re.compile(
    r"^(read_|glob|sniff_|parquet_|query|external_query|getenv|current_setting|load|"
    r"install|attach|pragma|copy|export|import|system|shell|ml\.|ai\.|vector_search|"
    r"session_user|current_user)", re.IGNORECASE)
_BLOCKED_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop,
                  exp.Alter, exp.Command, exp.Into, exp.Set, exp.Use, exp.Transaction)


class UnsafeSQL(ValueError):
    """The query is not a single read-only SELECT over the allowed tables."""


def guard_sql(sql: str, read: str, write: str, qualify_project: str | None = None,
              allowed: frozenset[str] = ALLOWED_TABLES) -> str:
    """Validate a query and return it re-qualified for the target warehouse."""
    try:
        statements = [s for s in sqlglot.parse(sql, read=read) if s is not None]
    except sqlglot.errors.ParseError as exc:
        raise UnsafeSQL(f"Could not parse SQL: {exc}") from exc
    if len(statements) != 1:
        raise UnsafeSQL("Exactly one statement is allowed.")
    tree = statements[0]
    if not isinstance(tree, exp.Query):
        raise UnsafeSQL("Only SELECT queries are allowed.")
    for node in tree.walk():
        if isinstance(node, _BLOCKED_NODES):
            raise UnsafeSQL(f"{type(node).__name__} is not allowed.")
        if isinstance(node, exp.Func):
            name = node.sql_name() if not isinstance(node, exp.Anonymous) else node.name
            if _BLOCKED_FUNCTIONS.match(str(name)):
                raise UnsafeSQL(f"Function {name} is not allowed.")

    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise UnsafeSQL("Table functions are not allowed.")
        name = table.name.lower()
        if name in cte_names and not table.db:
            continue
        if name not in allowed:
            raise UnsafeSQL(f"Table {table.sql()} is not one of the allowed tables.")
        if table.db and table.db.lower() != MARTS_DATASET:
            raise UnsafeSQL(f"Only the {MARTS_DATASET} dataset can be queried.")
        table.set("db", exp.to_identifier(MARTS_DATASET))
        table.set("catalog", exp.to_identifier(qualify_project) if qualify_project else None)

    limit = tree.args.get("limit")
    if limit is None:
        tree = tree.limit(MAX_ROWS)
    else:
        value = limit.expression
        if not (isinstance(value, exp.Literal) and value.is_int) or int(value.this) > MAX_ROWS:
            tree = tree.limit(MAX_ROWS)
    return tree.sql(dialect=write)


def run_guarded(wh: Warehouse, sql: str, read: str | None = None) -> tuple[str, pd.DataFrame]:
    project = getattr(wh, "project", None)
    safe = guard_sql(sql, read=read or wh.dialect, write=wh.dialect, qualify_project=project)
    if wh.dialect == "bigquery":
        scanned = wh.dry_run_bytes(safe)  # type: ignore[attr-defined]
        if scanned > wh.max_bytes_billed:  # type: ignore[attr-defined]
            raise UnsafeSQL(f"Query would scan {scanned:,} bytes - over the cap.")
    return safe, wh.query(safe)


# --------------------------------------------------------------------------- schema
def schema_context(marts_yml: Path = DBT_DIR / "models" / "marts" / "_marts.yml") -> str:
    """Describe the allowed tables for the prompt, straight from the dbt docs."""
    models = yaml.safe_load(marts_yml.read_text(encoding="utf-8"))["models"]
    lines = []
    for model in models:
        if model["name"] not in ALLOWED_TABLES:
            continue
        lines.append(f"TABLE {model['name']}: {' '.join(model.get('description', '').split())}")
        for col in model.get("columns", []):
            desc = " ".join(col.get("description", "").split())
            lines.append(f"  - {col['name']}" + (f": {desc}" if desc else ""))
    return "\n".join(lines)


SYSTEM_PROMPT = """You translate questions about a person's bank account into ONE SQL query.
Rules:
- Dialect: {dialect}. Write a single SELECT (CTEs allowed). Never modify data.
- Use only these tables, unqualified (no dataset or project prefix):
{schema}
- Always filter to account_id = '{account_id}'.
- "Today" is {as_of} (the end of the data). Interpret "last month", "last 30 days" etc.
  relative to that date.
- Spending questions: use spend_amount (positive = spent). Use merchant_name and
  category values exactly as they appear in the data, e.g. 'Tesco', 'Takeaways'.
- Return at most 50 rows, with readable column names.
"""


class SQLAnswer(BaseModel):
    sql: str = Field(description="The SQL query")
    explanation: str = Field(description="One sentence on how the query answers the question")


@dataclass
class AskResult:
    question: str
    sql: str | None
    explanation: str
    data: pd.DataFrame | None
    error: str | None = None
    quota_exhausted: bool = False

    @property
    def headline(self) -> str | None:
        if self.data is None or self.data.shape != (1, 1):
            return None
        value = self.data.iat[0, 0]
        try:
            return f"£{float(value):,.2f}" if "count" not in self.data.columns[0].lower() \
                else f"{int(value):,}"
        except (TypeError, ValueError):
            return str(value)

    def to_markdown(self) -> str:
        if self.error:
            return f"**{self.question}**\n\nCould not answer: {self.error}"
        parts = [f"**{self.question}**", "", self.explanation, "", f"```sql\n{self.sql}\n```", ""]
        if self.headline:
            parts.append(f"Answer: **{self.headline}**")
        elif self.data is not None:
            parts.append(self.data.head(20).to_markdown(index=False))
        return "\n".join(parts)


def _as_of(wh: Warehouse, account_id: str) -> str:
    from ..warehouse import read_table

    return str(pd.to_datetime(read_table(wh, "dim_account", account_id)
                              .iloc[0].last_transaction_date).date())


def ask(wh: Warehouse, question: str, account_id: str | None = None, llm=generate_json) -> AskResult:
    account_id = account_id or "acc_priya_current"
    system = SYSTEM_PROMPT.format(
        dialect="DuckDB" if wh.dialect == "duckdb" else "BigQuery GoogleSQL",
        schema=schema_context(), account_id=account_id, as_of=_as_of(wh, account_id))
    try:
        answer = llm(question, SQLAnswer, system)
    except LLMUnavailable as exc:
        return AskResult(question, None, "", None, error=str(exc),
                         quota_exhausted=isinstance(exc, QuotaExhausted))
    try:
        safe_sql, data = run_guarded(wh, answer.sql)
    except UnsafeSQL as exc:
        return AskResult(question, answer.sql, answer.explanation, None, error=f"Blocked: {exc}")
    except Exception as exc:  # SQL that parses but fails to run
        return AskResult(question, answer.sql, answer.explanation, None,
                         error=f"Query failed: {exc}")
    return AskResult(question, safe_sql, answer.explanation, data)


# ------------------------------------------------------------------------ evaluation
EVAL_FILE = Path(__file__).parent / "eval" / "questions.yaml"


def _first_numeric(df: pd.DataFrame) -> list[float]:
    for col in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[col]) or pd.api.types.is_bool_dtype(df[col]):
            continue
        values = pd.to_numeric(df[col], errors="coerce")
        if values.notna().all() and len(values):
            return sorted(round(float(v), 2) for v in values)
    return []


def results_match(expected: pd.DataFrame, actual: pd.DataFrame) -> bool:
    exp_values, act_values = _first_numeric(expected), _first_numeric(actual)
    if not exp_values or len(exp_values) != len(act_values):
        return False
    return all(abs(e - a) <= max(0.01, 0.01 * abs(e)) for e, a in zip(exp_values, act_values, strict=True))


def run_eval_set(wh: Warehouse, llm=generate_json) -> str:
    """Score Ask-your-money on the question set. Stops early if the daily quota runs out,
    and only scores questions Gemini actually answered."""
    cases = yaml.safe_load(EVAL_FILE.read_text(encoding="utf-8"))["questions"]
    rows, quota_hit = [], False
    for case in cases:
        if quota_hit:
            rows.append({"question": case["question"], "correct": "not run",
                         "note": "skipped - Gemini daily limit"})
            continue
        _, expected = run_guarded(wh, case["reference_sql"], read="duckdb")
        result = ask(wh, case["question"], case["account_id"], llm=llm)
        if result.error and "GEMINI_API_KEY" in result.error:
            return f"Can't run the eval set: {result.error}"
        if result.quota_exhausted:
            quota_hit = True
            rows.append({"question": case["question"], "correct": "not run",
                         "note": "Gemini daily limit reached"})
            continue
        ok = result.data is not None and results_match(expected, result.data)
        rows.append({"question": case["question"], "correct": "yes" if ok else "no",
                     "note": result.error or ""})
    df = pd.DataFrame(rows)
    answered = df[df.correct != "not run"]
    correct = int((answered.correct == "yes").sum())
    table = df.to_markdown(index=False)
    if len(answered) < len(df):
        return (f"Ask-your-money: **incomplete** - {correct} of {len(answered)} answered "
                f"questions correct; {len(df) - len(answered)} not run because Gemini's "
                "free-tier daily limit was reached. Run `pfa eval-sql` again after it resets "
                f"(8am UK).\n\n{table}")
    return f"Ask-your-money accuracy: **{correct / len(df):.0%}** ({correct}/{len(df)} questions)\n\n{table}"
