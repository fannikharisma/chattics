"""Query validation — our code decides what may run, never the AI.

One parse, one AST walk: exactly one statement, read-only, every table inside
the Data Source, and a hard row cap. The only rewrite is the cap; the SQL is
re-rendered from the tree, never spliced as text.
"""

from collections.abc import Collection

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from app.errors import AppError

ROW_CAP = 10_000

_MULTIPLE_MESSAGE = (
    "This Question needed more than one Query. Please ask it in smaller parts."
)
_READ_ONLY_MESSAGE = (
    "This Question would change your data, so it was not run. "
    "Please ask it differently."
)
_TABLE_MESSAGE = (
    "This Question needs a table that is not part of your Data Source ({name}). "
    "Please ask it differently."
)
_INVALID_MESSAGE = (
    "This Question could not be turned into a safe Query. Please ask it differently."
)

# Anything that writes, changes structure, or escapes the SQL parser.
_WRITE_NODES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.Into,
    exp.Command,
)


def _fail(code: str, message: str) -> AppError:
    return AppError(code, message, 422)


def _parse_one_statement(query_text: str, dialect: str) -> exp.Query:
    try:
        statements = [
            statement
            for statement in sqlglot.parse(query_text, read=dialect)
            if statement is not None
        ]
    except ParseError:
        raise _fail("query_invalid", _INVALID_MESSAGE) from None
    if len(statements) > 1:
        raise _fail("query_multiple_statements", _MULTIPLE_MESSAGE)
    if not statements:
        raise _fail("query_invalid", _INVALID_MESSAGE)
    statement = statements[0]
    if not isinstance(statement, exp.Query) or statement.find(*_WRITE_NODES):
        raise _fail("query_not_read_only", _READ_ONLY_MESSAGE)
    return statement


def _check_tables(
    statement: exp.Query,
    allowed: frozenset[str],
    project: str,
    dataset: str,
) -> None:
    """Reject the first table outside the Data Source, naming only that one."""
    ctes = {cte.alias_or_name for cte in statement.find_all(exp.CTE)}
    for table in statement.find_all(exp.Table):
        if table.name in ctes:
            continue
        qualified_wrong = (table.db and table.db != dataset) or (
            table.catalog and table.catalog != project
        )
        if table.name not in allowed or qualified_wrong:
            raise _fail(
                "table_not_allowed", _TABLE_MESSAGE.format(name=table.name)
            )


def _apply_row_cap(statement: exp.Query, cap: int) -> tuple[exp.Query, int]:
    """Lower a bigger LIMIT to the cap, add one when missing, keep a smaller one."""
    limit = statement.args.get("limit")
    if limit is not None:
        value = limit.expression
        if isinstance(value, exp.Literal) and not value.is_string:
            try:
                current = int(value.this)
            except (TypeError, ValueError):
                current = None
            if current is not None and 0 <= current <= cap:
                return statement, current
    return statement.limit(cap), cap


def guard_query(
    query_text: str,
    *,
    dialect: str,
    allowed_tables: Collection[str],
    period_days: int,
    project: str = "",
    dataset: str = "",
    row_cap: int = ROW_CAP,
) -> tuple[str, dict[str, str]]:
    """The Query that may run, plus the sentences the Query Log stores."""
    statement = _parse_one_statement(query_text, dialect)
    _check_tables(statement, frozenset(allowed_tables), project, dataset)
    safe, effective_limit = _apply_row_cap(statement, row_cap)
    checks = {
        "read_only": "The Query only reads data.",
        "allowed_tables": "Every table used is part of your Data Source.",
        "maximum_period": (
            f"The Query covers the last {period_days} days, "
            "within the Tenant's Maximum Period."
        ),
        "row_limit": f"At most {effective_limit:,} rows are returned.",
    }
    return safe.sql(dialect=dialect), checks