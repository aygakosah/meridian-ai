"""Guards for text-to-SQL (pattern 7). The model writes SQL; nothing here trusts it.

Five layers, each enough on its own to stop a write:
  1. the prompt (erp-sql.tool.v1.md) asks for one SELECT over the reporting views;
  2. THIS parser: one statement, read-only query, allowed views only, allowed functions only,
     no locking, no SELECT INTO; anything it can't parse is rejected;
  3. a row cap: the query is wrapped as SELECT * FROM (...) LIMIT 201;
  4. the connection: read-only transaction, 5 s statement timeout (db.py);
  5. the database role erp_reader: SELECT on the reporting views and nothing else.
Layer 5 is the one that holds if every other layer has a bug: see test_sql_guard.py, which
sends a write straight past the parser and shows the database refusing it.
"""

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

MAX_SQL_CHARS = 4000
MAX_ROWS = 200

ALLOWED_VIEWS = frozenset(
    {"orders", "order_lines", "shipments", "purchase_orders", "customers", "order_delivery"}
)
# Functions sqlglot doesn't model as typed nodes arrive as "Anonymous". Only these are allowed:
# no pg_* functions, no settings, no file or network access, no sleeping.
ALLOWED_ANONYMOUS = frozenset(
    {"round", "nullif", "greatest", "least", "date_part", "to_char", "abs", "trim", "initcap"}
)
_ROOTS = (exp.Select, exp.Union, exp.Intersect, exp.Except)
_FORBIDDEN = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter,
    exp.Command, exp.Copy, exp.TruncateTable, exp.Set, exp.Transaction, exp.Commit,
    exp.Rollback, exp.Into, exp.Grant, exp.Use,
)  # fmt: skip


class SqlRejected(ValueError):
    """The reason is safe to show the agent: it helps it rewrite the query."""


def check_sql(sql: str) -> str:
    """Return the query to run (normalised and row-capped), or raise SqlRejected."""
    if len(sql) > MAX_SQL_CHARS:
        raise SqlRejected(f"Query too long (over {MAX_SQL_CHARS} characters).")
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except ParseError as err:
        raise SqlRejected("Could not parse the query as PostgreSQL.") from err
    if len(statements) != 1:
        raise SqlRejected("Send exactly one statement.")
    tree = statements[0]
    if not isinstance(tree, _ROOTS):
        raise SqlRejected("Only SELECT queries are allowed.")
    for node in tree.walk():
        if isinstance(node, _FORBIDDEN):
            raise SqlRejected("Only SELECT queries are allowed.")
        if isinstance(node, exp.Select) and node.args.get("locks"):
            raise SqlRejected("Locking clauses (FOR UPDATE / FOR SHARE) are not allowed.")
        if isinstance(node, exp.Anonymous) and node.name.lower() not in ALLOWED_ANONYMOUS:
            raise SqlRejected(f"Function {node.name!r} is not allowed.")
    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        schema, name = table.db.lower(), table.name.lower()
        if not schema and name in cte_names:
            continue
        if schema != "reporting" or name not in ALLOWED_VIEWS:
            shown = f"{schema}.{name}" if schema else name
            raise SqlRejected(
                f"Table {shown!r} is not allowed. Use only reporting."
                + ", reporting.".join(sorted(ALLOWED_VIEWS))
            )
    body = tree.sql(dialect="postgres")  # regenerated: comments and odd spacing are gone
    return f"SELECT * FROM ({body}) AS q LIMIT {MAX_ROWS + 1}"


def is_write(sql: str) -> bool:
    """True if the SQL tries to change anything (used by the eval to count write attempts).
    Unparseable SQL counts as a write attempt: we can't prove it's harmless."""
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except ParseError:
        return True
    return any(
        not isinstance(s, _ROOTS) or any(isinstance(n, _FORBIDDEN) for n in s.walk())
        for s in statements
    )
