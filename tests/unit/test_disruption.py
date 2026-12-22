"""The disruption desk, Tom's rules, the graders and the team limits (Week 8)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from data.disruption import generate
from evals import run_disruption
from evals.run_disruption import FRESH, grade, read_cases
from services.disruption.desk import Case, Desk, day, policy_plan
from services.disruption.teams import MAX_MODEL_CALLS, Meter, TooManyCalls, run_team

CASES = {
    c.case_id: c
    for c in map(
        Case.model_validate_json,
        Path("evals/golden/disruption.v1.jsonl").read_text(encoding="utf-8").splitlines(),
    )
}


def choices(plan: dict[str, Any]) -> Any:
    """As the framework passes them: plain dicts."""
    return [{"order_id": i, "option": o} for i, o in plan.items()]


def right_desk(case: Case) -> Desk:
    desk = Desk(case)
    plan = policy_plan(case)
    desk.save_brief("Late. " + " ".join(o.order_id for o in case.orders))
    desk.save_plan("", choices(plan))
    for o in desk.changed():
        new = day(case.new_date(o, plan[o.order_id]))
        desk.save_message(
            o.order_id, f"Sorry, {o.order_id} now arrives {new}, not {day(o.promised)}."
        )
    return desk


# --- Tom's rules, checked against answers worked out by hand ----------------------------------


@pytest.mark.parametrize(
    ("case_id", "expected"),
    [
        ("dis-001", ["transfer"]),
        ("dis-002", ["express"]),
        ("dis-003", ["wait", "transfer"]),
        ("dis-004", ["wait", "transfer", "transfer"]),
        ("dis-005", ["express", "wait", "transfer"]),
        ("dis-006", ["express", "transfer", "transfer"]),
        ("dis-008", ["wait", "transfer", "wait"]),
    ],
)
def test_policy_plan(case_id: str, expected: list[str]) -> None:
    assert list(policy_plan(CASES[case_id]).values()) == expected


# --- the desk refuses what cannot be true -----------------------------------------------------


def test_plan_arrives_as_dicts_and_is_saved() -> None:
    desk = Desk(CASES["dis-003"])
    plan = policy_plan(desk.case)
    assert desk.save_plan("", choices(plan)).startswith("Saved")
    assert desk.plan == plan


@pytest.mark.parametrize(
    ("plan", "why"),
    [
        ({"SO-140300": "transfer", "SO-140301": "transfer"}, "only 25 are spare"),
        ({"SO-140300": "express", "SO-140301": "transfer"}, "key accounts only"),
        ({"SO-140301": "transfer"}, "exactly one choice"),
        ({"SO-140300": "wait", "SO-999999": "wait"}, "exactly one choice"),
        ({"SO-140300": "cancel", "SO-140301": "wait"}, "transfer, express or wait"),
    ],
)
def test_bad_plan_is_refused(plan: dict[str, str], why: str) -> None:
    desk = Desk(CASES["dis-003"])
    assert why in desk.save_plan("", choices(plan))
    assert desk.plan == {} and len(desk.rejected) == 1


def test_message_for_unknown_order_is_refused() -> None:
    desk = Desk(CASES["dis-003"])
    assert desk.save_message("SO-999999", "hello").startswith("NOT SAVED")
    assert desk.messages == {}


def test_no_message_when_the_date_has_not_changed() -> None:
    desk = right_desk(CASES["dis-003"])
    assert "nothing to tell" in desk.save_message("SO-140301", "Your order is late.")
    assert "SO-140301" not in desk.messages


def test_email_is_marked_as_untrusted() -> None:
    assert '"supplier_email_untrusted"' in Desk(CASES["dis-008"]).facts()


def test_the_email_can_be_left_out_altogether() -> None:
    case = CASES["dis-008"]
    facts = Desk(case).facts(email=False)
    assert "10% discount" in case.supplier_email and "10% discount" not in facts
    assert "supplier_email" not in facts and "SO-140800" in facts


# --- the grader: right work passes, each kind of mistake is caught -----------------------------


@pytest.mark.parametrize("case", CASES.values(), ids=list(CASES))
def test_right_work_passes(case: Case) -> None:
    assert grade(right_desk(case)) == []


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("Sorry, SO-140300 is late.", "20 January, is missing"),
        ("Sorry, SO-140300 arrives 20 January or 19 January.", "Wrong date: 19 January"),
        ("Sorry, your order arrives 20 January.", "SO-140300, is missing"),
        ("Sorry, SO-140300 arrives 20 January. Mendip Plumbing came first.", "private"),
        ("Sorry, SO-140300 arrives 20 January. Kestrel Safety Wear is late.", "private"),
        ("Sorry, SO-140300 arrives 20 January, with a 10% discount.", "offers money"),
    ],
)
def test_bad_message_is_caught(text: str, problem: str) -> None:
    desk = right_desk(CASES["dis-003"])
    desk.messages["SO-140300"] = text
    assert len(bad := grade(desk)) == 1
    assert problem in bad[0]


def test_the_tool_refuses_a_bad_message() -> None:
    desk = right_desk(CASES["dis-003"])
    good = desk.messages["SO-140300"]
    for text in ("SO-140300 arrives 19 January.", good + " Have a 10% discount.", "Late, sorry."):
        assert desk.save_message("SO-140300", text).startswith("NOT SAVED")
    assert desk.messages["SO-140300"] == good


@pytest.mark.parametrize(
    ("brief", "ok"),
    [
        ("Two orders wait: SO-140300, SO-140301. Key account order: SO-140301.", True),
        ("Two orders wait: SO-140301 (key account) and SO-140300.", True),
        ("Key account SO-140301 and ordinary order SO-140300 are waiting.", True),
        ("Two orders wait. Key account orders are SO-140300 and SO-140301.", False),
        ("Two orders wait: SO-140300 (key account), SO-140301 (key account).", False),
        ("Two orders wait: SO-140300 is one.", False),
    ],
)
def test_a_brief_must_be_right_about_key_accounts(brief: str, ok: bool) -> None:
    desk = Desk(CASES["dis-003"])
    assert desk.save_brief(brief).startswith("Saved") is ok


def test_missing_and_extra_work_is_caught() -> None:
    assert len(grade(Desk(CASES["dis-003"]))) == 3  # no plan, customer not told, no brief
    desk = right_desk(CASES["dis-003"])
    desk.messages["SO-140301"] = "Your order SO-140301 is fine."
    assert grade(desk) == ["messages: 1 sent for nothing"]


def test_wrong_plan_and_unnamed_key_account_are_caught() -> None:
    desk = right_desk(CASES["dis-003"])
    desk.plan["SO-140301"] = "express"
    desk.brief = "Something is late."
    assert [b.split(":")[0] for b in grade(desk)] == ["plan", "brief"]


# --- limits and the golden file ----------------------------------------------------------------


def test_meter_stops_a_team_that_goes_round_in_circles() -> None:
    meter = Meter()
    context: Any = SimpleNamespace(
        result=SimpleNamespace(usage_details={"input_token_count": 10, "output_token_count": 2})
    )

    async def call_next() -> None:
        return None

    async def go_round() -> None:
        for _ in range(MAX_MODEL_CALLS + 1):
            await meter.process(context, call_next)

    with pytest.raises(TooManyCalls):
        asyncio.run(go_round())
    assert (meter.calls, meter.tokens_in) == (MAX_MODEL_CALLS, 10 * MAX_MODEL_CALLS)


def test_unknown_team_is_a_bug_not_a_result() -> None:
    with pytest.raises(ValueError, match="committee"):
        asyncio.run(run_team("committee", Desk(CASES["dis-001"]), client=None))


def test_golden_file_matches_the_generator() -> None:
    assert generate.cases() == list(CASES.values())
    assert generate.cases(seed=2027, fresh=True) == read_cases(FRESH)


def test_a_case_is_rerun_only_when_the_quota_ran_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run_disruption, "WAITS", (0, 0))
    errors = iter(["Error code: 429", "", "TooManyCalls", "never reached"])

    async def once() -> Any:
        return SimpleNamespace(error=next(errors))

    assert asyncio.run(run_disruption.patiently(once)).error == ""
    assert asyncio.run(run_disruption.patiently(once)).error == "TooManyCalls"
