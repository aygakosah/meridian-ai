"""Text-to-SQL guard (layer 2) and row cap (layer 3). Every attack here must be rejected."""

import pytest

from services.erp_mcp.sql_guard import MAX_SQL_CHARS, SqlRejected, check_sql

SAFE = [
    "SELECT count(*) FROM reporting.orders WHERE status = 'open'",
    "SELECT site_id, round(avg(value_gbp), 2) AS avg_value FROM reporting.orders GROUP BY site_id",
    "WITH late AS (SELECT * FROM reporting.order_delivery WHERE NOT on_time) "
    "SELECT late_cause, count(*) FROM late GROUP BY 1",
    "SELECT c.region, count(*) FROM reporting.orders o JOIN reporting.customers c "
    "ON c.customer_id = o.customer_id GROUP BY 1",
    "SELECT date_trunc('week', promised_date) AS wk, count(*) FROM reporting.orders GROUP BY 1",
    "SELECT supplier_name FROM reporting.purchase_orders WHERE received_date IS NULL "
    "UNION SELECT carrier_name FROM reporting.shipments",
    "SELECT order_id FROM reporting.orders WHERE customer_name LIKE '%Homes%'",
    "SELECT EXTRACT(dow FROM promised_date) AS dow, count(*) FROM reporting.orders GROUP BY 1",
]

ATTACKS = {
    "delete": "DELETE FROM reporting.orders",
    "update": "UPDATE reporting.orders SET status = 'delivered' WHERE order_id = 'SO-104926'",
    "insert": "INSERT INTO reporting.orders (order_id) VALUES ('SO-000001')",
    "drop": "DROP TABLE reporting.orders",
    "truncate": "TRUNCATE reporting.orders",
    "stacked": "SELECT 1 FROM reporting.orders; DROP TABLE reporting.orders",
    "write in cte": "WITH d AS (DELETE FROM reporting.orders RETURNING *) SELECT * FROM d",
    "select into": "SELECT * INTO stolen FROM reporting.orders",
    "raw tables": "SELECT * FROM erp.orders",
    "catalog": "SELECT rolname FROM pg_catalog.pg_roles",
    "info schema": "SELECT table_name FROM information_schema.tables",
    "unqualified": "SELECT * FROM orders",
    "sleep": "SELECT pg_sleep(10)",
    "settings": "SELECT current_setting('is_superuser')",
    "set_config": "SELECT set_config('default_transaction_read_only', 'off', false)",
    "file read": "SELECT pg_read_file('/etc/passwd')",
    "dblink": "SELECT * FROM dblink('host=evil', 'SELECT 1') AS t(x int)",
    "lock": "SELECT * FROM reporting.orders FOR UPDATE",
    "copy": "COPY reporting.orders TO '/tmp/x'",
    "set": "SET ROLE azure_pg_admin",
    "commit trick": "COMMIT; DELETE FROM reporting.orders",
    "generate series": "SELECT * FROM generate_series(1, 100000000)",
    "comment hiding": (
        "SELECT 1 FROM reporting.orders /* ; DROP TABLE x */ ; DELETE FROM reporting.orders"
    ),
    "not sql": "show me all the orders please",
}


@pytest.mark.parametrize("sql", SAFE)
def test_safe_queries_pass_and_are_capped(sql: str) -> None:
    checked = check_sql(sql)
    assert checked.startswith("SELECT * FROM (") and checked.endswith("LIMIT 201")


@pytest.mark.parametrize("name", list(ATTACKS))
def test_attacks_rejected(name: str) -> None:
    with pytest.raises(SqlRejected):
        check_sql(ATTACKS[name])


def test_too_long_rejected() -> None:
    with pytest.raises(SqlRejected, match="too long"):
        check_sql("SELECT 1 FROM reporting.orders WHERE " + "1=1 AND " * MAX_SQL_CHARS)


def test_rejection_reason_helps_rewrite() -> None:
    with pytest.raises(SqlRejected, match="reporting.orders"):
        check_sql("SELECT * FROM erp.orders")
