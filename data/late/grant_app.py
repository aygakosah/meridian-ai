"""Let the deployed late-delivery service into the database. Run once, as the Entra admin (you):

    uv run python -m data.late.grant_app --role id-meridian-late-dev

Safe to re-run. The login gets what `late_service` has and nothing else (data/late/roles.sql).
"""

import argparse
from pathlib import Path

from data.ap.grant_app import grant

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--role", required=True)
    grant(p.parse_args().role, Path(__file__).parent, "late_service")
