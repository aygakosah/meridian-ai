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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--anchor", type=date.fromisoformat, default=date.today())
    a = ap.parse_args()
    data = generate(a.anchor)
    with connect() as conn, conn.cursor() as cur:
        cur.execute((HERE / "schema.sql").read_text(encoding="utf-8"))
        cur.execute((HERE / "roles.sql").read_text(encoding="utf-8"))
        for table in TABLES:
            rows = getattr(data, table)
            if table == "purchase_orders":
                # Ops POs are received in full; AP POs (Week 7) carry their own received quantity.
                rows = [(*po, po[4] if po[6] else None, BUYERS[po[1]]) for po in rows]
                rows += [po.erp_row() for po in generate_ap(a.anchor).purchase_orders]
            with cur.copy(f"COPY erp.{table} FROM STDIN") as cp:
                for row in rows:
                    cp.write_row(row)
            print(f"{table:16} {len(rows):6}")
        cur.execute("ANALYZE")
    print(f"loaded, anchor date {a.anchor}")


if __name__ == "__main__":
    main()
