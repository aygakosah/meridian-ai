"""Give an app's managed identity a read-only login to the ERP database. Run once, as the Entra
admin (you), after `terraform apply` creates the identity:

    uv run python -m data.erp.grant_app --role id-meridian-erp-mcp-dev

Safe to re-run. The login can only read the reporting views (via erp_reader), in read-only
transactions with a 5 s statement timeout, so it doesn't rely on the app's own code for any of
that. (The app also sets them per connection: two layers.)
"""

import argparse
import re

from psycopg import sql

from data.erp.load import connect


def grant(role: str) -> None:
    if not re.fullmatch(r"id-meridian-[a-z0-9-]+", role):
        raise SystemExit(f"unexpected role name {role!r}: expected a Meridian identity name")
    # The pgaadauth functions live only in the built-in `postgres` database. Roles are
    # server-wide, so creating and granting from there covers the `erp` database too.
    with connect("postgres") as conn:
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
        if not exists:
            # Official managed-identity guide: create the login from the identity's name.
            conn.execute("SELECT * FROM pgaadauth_create_principal(%s, false, false)", (role,))
        r = sql.Identifier(role)
        conn.execute(sql.SQL("GRANT erp_reader TO {}").format(r))
        conn.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(r))
        conn.execute(sql.SQL("ALTER ROLE {} SET statement_timeout = '5s'").format(r))
        conn.commit()
        rows = conn.execute(
            """SELECT r.rolname, m.rolname AS member_of, r.rolcanlogin, r.rolsuper
               FROM pg_roles r
               LEFT JOIN pg_auth_members am ON am.member = r.oid
               LEFT JOIN pg_roles m ON m.oid = am.roleid
               WHERE r.rolname = %s""",
            (role,),
        ).fetchall()
        print(rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--role", required=True)
    grant(p.parse_args().role)
