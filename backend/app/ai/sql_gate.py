"""
ai/sql_gate.py - The SQL access gate.

When SQL comes from an LLM (or a user), never run it directly. This gate
parses the SQL properly (with `sqlglot`, not string matching) and only lets
it through if:
  1. it is exactly ONE statement,
  2. it is a SELECT (no INSERT/UPDATE/DELETE/DROP/...),
  3. every table it touches is on the allow-list,
  4. it has a LIMIT no bigger than MAX_ROWS (we add or lower it).
"""

# ---------------------------------------------------------------- imports
import sqlglot              # Parses SQL text into a tree we can inspect
from sqlglot import exp     # The node types in that tree (Select, Table, ...)

# The only tables anyone may read.
ALLOWED_TABLES = {"course_stats"}
# The most rows one query may return.
MAX_ROWS = 100


class SQLGateError(ValueError):
    """Raised when SQL is not allowed. The message is safe to show the user."""


def check_sql(sql: str, dialect: str = "sqlite") -> str:
    """Returns a SAFE version of the SQL, or raises SQLGateError."""

    # ---- Step 0: parse. Text that isn't valid SQL is rejected.
    try:
        statements = sqlglot.parse(sql, read=dialect)
    except sqlglot.errors.ParseError as exc:
        raise SQLGateError("Could not parse the SQL") from exc

    # ---- Rule 1: exactly one statement (blocks "SELECT ...; DROP TABLE ...").
    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        raise SQLGateError("Exactly one SQL statement is allowed")
    statement = statements[0]

    # ---- Rule 2: must be a SELECT (read-only).
    if not isinstance(statement, exp.Select):
        raise SQLGateError("Only SELECT queries are allowed")

    # ---- Rule 3: only allowed tables, including inside joins and subqueries.
    # Names defined with WITH ... AS (CTEs) are temporary names, not real tables.
    cte_names = {cte.alias_or_name.lower() for cte in statement.find_all(exp.CTE)}
    # find_all walks the WHOLE query tree, so hidden tables are found too.
    tables = {t.name.lower() for t in statement.find_all(exp.Table)} - cte_names
    blocked = tables - ALLOWED_TABLES
    if blocked:
        raise SQLGateError(f"Tables not allowed: {', '.join(sorted(blocked))}")

    # ---- Rule 4: make sure there is a LIMIT no larger than MAX_ROWS.
    limit = statement.args.get("limit")
    current = None
    if limit is not None:
        try:
            current = int(limit.expression.this)   # The number after LIMIT
        except (AttributeError, TypeError, ValueError):
            current = None                         # Not a plain number - replace it
    if current is None or current > MAX_ROWS:
        statement = statement.limit(MAX_ROWS)

    # Turn the checked tree back into SQL text.
    return statement.sql(dialect=dialect)
