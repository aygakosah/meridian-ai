"""Let the deployed invoice service into the database. Run once, as the Entra admin (you), after
`terraform apply` creates its identity:

    uv run python -m data.ap.grant_app --role id-meridian-ap-dev --demo-approver

Safe to re-run. The login gets what `ap_service` has and nothing else: it cannot edit the audit
trail, undo a payment or add an approver (data/ap/roles.sql).

--demo-approver makes YOU every kind of approver, so one person can show the whole flow. Dev
only: in real use each role is a different person, and nobody approves their own order.
"""

import argparse
import re
import subprocess
from pathlib import Path

from psycopg import sql

from data.erp.load import connect

ROLES = [("site_manager", s) for s in ("LDS", "DAV", "BRS")]
ROLES += [("financial_controller", "*"), ("cfo", "*")]


def grant(role: str, folder: Path = Path(__file__).parent, group: str = "ap_service") -> None:
    """Make a login for an app's identity and put it in `group`."""
    if not re.fullmatch(r"id-meridian-[a-z0-9-]+", role):
        raise SystemExit(f"unexpected role name {role!r}: expected a Meridian identity name")
    with connect() as conn:  # the tables and `group` must exist, with today's columns
        for name in ("schema.sql", "roles.sql"):
            conn.execute((folder / name).read_text(encoding="utf-8"))
    # The pgaadauth functions live only in the built-in `postgres` database. Roles are server-wide.
    with connect("postgres") as conn:
        if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone():
            conn.execute("SELECT * FROM pgaadauth_create_principal(%s, false, false)", (role,))
        r = sql.Identifier(role)
        conn.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(group), r))
        conn.execute(sql.SQL("ALTER ROLE {} SET statement_timeout = '10s'").format(r))
        member_of = conn.execute(
            """SELECT array_agg(g.rolname::text) FROM pg_auth_members m
               JOIN pg_roles g ON g.oid = m.roleid JOIN pg_roles r ON r.oid = m.member
               WHERE r.rolname = %s""",
            (role,),
        ).fetchone()
    print(f"{role} is a member of {member_of}")


def demo_approver() -> None:
    oid = subprocess.run(
        "az ad signed-in-user show --query id -o tsv",
        shell=True, capture_output=True, text=True, check=True,
    ).stdout.strip()  # fmt: skip
    with connect() as conn:
        conn.cursor().executemany(
            "INSERT INTO ap.approvers VALUES (%s, 'Demo approver', %s, %s) ON CONFLICT DO NOTHING",
            [(oid, role, site) for role, site in ROLES],
        )
    print("you can now approve for every role")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--role", required=True)
    p.add_argument("--demo-approver", action="store_true")
    a = p.parse_args()
    grant(a.role)
    if a.demo_approver:
        demo_approver()
