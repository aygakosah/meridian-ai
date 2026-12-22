"""The arithmetic behind docs/product/roi-ap-automation.md, so every figure can be re-run.

    uv run python -m data.ap.roi

Known = Ruth's records. Estimate = Ruth's gut feel. Assumed = ours, and not yet tested.
"""

from __future__ import annotations

from dataclasses import dataclass

INVOICES = 2380  # known: last month
PROBLEM_SHARE = 0.20  # estimate
ROUTINE_MIN, PROBLEM_MIN = 4, 25  # estimate
STAFF_COST = 37_000  # known: a year, all in
HOURS_A_YEAR = 1_650  # assumed: 37.5 h a week, less holidays and training
OVERTIME_HOURS = 40  # known: a month
DUPLICATES_LOST = 18_400 - 12_000  # known: a year, after recovery
DISCOUNTS_MISSED = 9_000  # estimate: a year
READING_COST = 0.008  # measured: £ per invoice, reading plus models


@dataclass(frozen=True)
class Case:
    name: str
    hands_free: float  # share of ROUTINE invoices nobody touches
    problem_min: float  # minutes left on a problem invoice
    overtime_cut: float
    duplicates_cut: float
    discounts_won: float
    run_cost: float  # £ a month: hosting and support, without READING_COST
    build_cost: float  # £, once


CASES = [
    Case("Low", 0.40, 25, 0.25, 0.50, 0.00, 900, 45_000),
    Case("Middle", 0.60, 20, 0.50, 0.75, 0.25, 700, 35_000),
    Case("High", 0.86, 15, 1.00, 0.90, 0.50, 500, 25_000),
]
HOURLY = STAFF_COST / HOURS_A_YEAR


def hours_now() -> float:
    minutes = (1 - PROBLEM_SHARE) * ROUTINE_MIN + PROBLEM_SHARE * PROBLEM_MIN
    return INVOICES * minutes / 60


def result(c: Case) -> dict[str, float]:
    routine_saved = (1 - PROBLEM_SHARE) * c.hands_free * ROUTINE_MIN
    problem_saved = PROBLEM_SHARE * (PROBLEM_MIN - c.problem_min)
    hours = INVOICES * (routine_saved + problem_saved) / 60
    cash = (
        OVERTIME_HOURS * c.overtime_cut * HOURLY * 12
        + DUPLICATES_LOST * c.duplicates_cut
        + DISCOUNTS_MISSED * c.discounts_won
    )
    # Overtime is part of the hours saved. Counting it in both would count it twice.
    freed = max(hours - OVERTIME_HOURS * c.overtime_cut, 0) * HOURLY * 12
    running = (c.run_cost + INVOICES * READING_COST) * 12
    net_cash, net_all = cash - running, cash + freed - running
    return {
        "hours saved a month": hours,
        "cash a year": cash,
        "value of freed time a year": freed,
        "running cost a year": running,
        "net a year, cash only": net_cash,
        "net a year, with freed time": net_all,
        "payback months, cash only": c.build_cost / net_cash * 12 if net_cash > 0 else float("inf"),
        "payback months, with freed time": c.build_cost / net_all * 12
        if net_all > 0
        else float("inf"),
    }


def main() -> None:
    print(f"time spent now: {hours_now():.0f} h a month; an hour costs £{HOURLY:.2f}")
    table = [result(c) for c in CASES]
    print(f"{'':34}" + "".join(f"{c.name:>10}" for c in CASES))
    for key in table[0]:
        print(f"{key:34}" + "".join(f"{r[key]:>10,.0f}" for r in table))


if __name__ == "__main__":
    main()
