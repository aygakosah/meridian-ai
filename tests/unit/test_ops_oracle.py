"""Date placeholders in the ops agent golden set."""

from datetime import date

import pytest

from evals.ops_oracle import resolve, resolve_args


@pytest.mark.parametrize(
    ("token", "today", "want"),
    [
        ("{today}", date(2026, 12, 16), "2026-12-16"),
        ("{today-28}", date(2026, 12, 16), "2026-11-18"),
        ("{month_start}", date(2026, 12, 16), "2026-12-01"),
        ("{last_month_start}", date(2026, 12, 16), "2026-11-01"),
        ("{last_month_end}", date(2026, 12, 16), "2026-11-30"),
        ("{last_month_start}", date(2027, 1, 5), "2026-12-01"),  # across a year end
        ("{last_month_end}", date(2027, 3, 1), "2027-02-28"),  # short month
    ],
)
def test_resolve(token: str, today: date, want: str) -> None:
    assert resolve(token, today) == want


def test_non_tokens_unchanged() -> None:
    assert resolve_args({"site": "LDS", "days_ahead": 5, "x": None}, date(2026, 12, 16)) == {
        "site": "LDS",
        "days_ahead": 5,
        "x": None,
    }


def test_unknown_token_rejected() -> None:
    with pytest.raises(ValueError):
        resolve("{yesterday}", date(2026, 12, 16))
