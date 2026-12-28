"""Prepare the `trial` database for a company's own orders. Run once, as the Entra admin (you),
after `terraform apply` creates it:

    uv run python -m data.trial.setup --role id-meridian-late-dev

Safe to run again, but it empties the trial database.
"""

import argparse
import re
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql

from data.erp.load import connect

DATA = Path(__file__).parent.parent
SCRIPTS = ("erp/schema.sql", "erp/roles.sql", "late/schema.sql", "late/roles.sql",
           "trial/schema.sql", "trial/roles.sql")  # fmt: skip


def prepare(conn: psycopg.Connection[Any]) -> None:
    if conn.info.dbname != "trial":  # erp/schema.sql drops tables: never run this on real ones
        raise SystemExit(f"refusing to run on database {conn.info.dbname!r}")
    for name in SCRIPTS:
        conn.execute((DATA / name).read_text(encoding="utf-8"))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--role", required=True, help="the late-delivery app's identity")
    role = p.parse_args().role
    if not re.fullmatch(r"id-meridian-[a-z0-9-]+", role):
        raise SystemExit(f"unexpected role name {role!r}: expected a Meridian identity name")
    with connect("trial") as conn:
        prepare(conn)
        conn.execute(sql.SQL("GRANT trial_importer TO {}").format(sql.Identifier(role)))
    print(f"trial database ready, {role} may import into it")


if __name__ == "__main__":
    main()
