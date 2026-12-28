"""Create the ERP schema, the reader role and load seeded data. Run as the Entra admin (you).

    uv run python -m data.erp.load --anchor 2026-12-14

Signs in with your `az login` (Entra token as the password); no database password exists.
"""

from __future__ import annotations

import argparse
import subprocess
from datetime import date
from pathlib import Path

import psycopg
from azure.identity import AzureCliCredential

from data.ap.generate import BUYERS, generate_ap
from data.erp.generate import generate
from data.erp.late import generate_late

HOST = "psql-meridian-dev-6600.postgres.database.azure.com"
HERE = Path(__file__).parent
TABLES = [
    "sites",
    "customers",
    "carriers",
    "suppliers",
    "products",
    "purchase_orders",
    "orders",
    "order_lines",
    "shipments",
    "stock",
]


def connect(dbname: str = "erp") -> psycopg.Connection:
    token = (
        AzureCliCredential().get_token("https://ossrdbms-aad.database.windows.net/.default").token
    )
    user = subprocess.run(
        "az account show --query user.name -o tsv",
        shell=True,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return psycopg.connect(host=HOST, dbname=dbname, user=user, password=token, sslmode="require")


def load(conn: psycopg.Connection, anchor: date) -> None:
    data = generate(anchor)
    late = generate_late(data, anchor)
    with conn.cursor() as cur:
        cur.execute((HERE / "schema.sql").read_text(encoding="utf-8"))
        cur.execute((HERE / "roles.sql").read_text(encoding="utf-8"))
        for table in TABLES:
            rows = getattr(data, table, []) + getattr(late, table, [])
            if table == "purchase_orders":
                # Ops POs are received in full; AP POs (Week 7) carry their own received quantity.
                rows = [(*po, po[4] if po[6] else None, BUYERS[po[1]]) for po in rows]
                rows += [po.erp_row() for po in generate_ap(anchor).purchase_orders]
            with cur.copy(f"COPY erp.{table} FROM STDIN") as cp:
                for row in rows:
                    cp.write_row(row)
            print(f"{table:16} {len(rows):6}")
        # Invoice and late-delivery state live in their own schemas and are kept. Their read access
        # has to be granted again, because schema.sql dropped the tables it was on.
        for service in ("ap", "late"):
            for name in ("schema.sql", "roles.sql"):
                cur.execute((HERE.parent / service / name).read_text(encoding="utf-8"))
        cur.execute("ANALYZE")
    print(f"loaded, anchor date {anchor}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--anchor", type=date.fromisoformat, default=date.today())
    a = p.parse_args()
    with connect() as conn:
        load(conn, a.anchor)


if __name__ == "__main__":
    main()
