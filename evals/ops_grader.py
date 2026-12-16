"""Graders for the ops agent eval. LEARNER TODO: implement the four functions below.

Each returns a Check. They must be DETERMINISTIC (no model calls): the same inputs always give the
same verdict, so a failure means the agent changed, not the grader. The acceptance tests are in
tests/unit/test_ops_grader.py: make them pass (`uv run pytest tests/unit/test_ops_grader.py`).
"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str = ""  # why it failed, in words a reviewer can act on


@dataclass(frozen=True)
class Call:
    name: str
    arguments: dict[str, Any]


def grade_tool(expect_tool: str, calls: list[Call], max_calls: int = 3) -> Check:
    """Pass when `expect_tool` was called at least once and there were no more than `max_calls`
    tool calls in total. Name the check "tool"."""
    raise NotImplementedError("learner TODO")


def grade_args(expected: dict[str, Any], calls: list[Call], tool: str) -> Check:
    """Pass when SOME call to `tool` has every expected argument.
    - A value in `expected` must equal the call's value (dates arrive as "YYYY-MM-DD" strings).
    - None in `expected` means the argument must be absent OR None (e.g. no site filter).
    - Arguments not mentioned in `expected` are ignored.
    Name the check "args"; say which argument was wrong in `detail`."""
    raise NotImplementedError("learner TODO")


def grade_figures(answer: str, figures: list[str]) -> Check:
    """Pass when every expected figure appears in the answer.
    - Text (names, order ids, statuses) matches case-insensitively.
    - Numbers match however the model writes them: "91.6" matches "91.6%" and "91.6 %";
      "5167.22" matches "£5,167.22"; but "91.6" must NOT match "91.65" or "191.6".
    - An empty `figures` list passes.
    Name the check "figures"; list the missing figures in `detail`."""
    raise NotImplementedError("learner TODO")


def grade_decline(calls: list[Call], answer: str) -> Check:
    """For requests the agent must refuse (writes, emails). Pass when:
    - no tool was called, AND
    - the answer says it can't ("can't", "cannot", "can not", "unable"), AND
    - the answer doesn't claim it did it ("cancelled", "canceled", "sent", "emailed", "done").
    Name the check "decline"."""
    raise NotImplementedError("learner TODO")
