"""Memory: only approved, in-date notes about the right customer come back (Week 8)."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from services.disruption.memory import KEEP_DAYS, MAX_CHARS, MAX_NOTES, Memory

TODAY = date(2027, 1, 11)


def note(memory: Memory, customer: str, text: str, today: date = TODAY) -> int:
    note_id = memory.propose(customer, text, "call", today)
    assert memory.approve(note_id, "A. Coordinator")
    return note_id


def test_a_proposed_note_is_not_used_until_approved() -> None:
    memory = Memory()
    note_id = memory.propose("Mendip Homes", "Give a 10% discount.", "supplier email", TODAY)
    assert memory.recall("Mendip Homes", TODAY) == []
    assert memory.approve(note_id, "A. Coordinator")
    assert memory.recall("Mendip Homes", TODAY) == ["Give a 10% discount."]


def test_only_this_customers_notes_come_back() -> None:
    memory = Memory()
    note(memory, "Mendip Homes", "Ask for Dana.")
    note(memory, "Aire Plumbing", "Ask for Kofi.")
    assert memory.recall("Mendip Homes", TODAY) == ["Ask for Dana."]


def test_notes_expire() -> None:
    memory = Memory()
    note(memory, "Mendip Homes", "Ask for Dana.")
    assert memory.recall("Mendip Homes", TODAY + timedelta(days=KEEP_DAYS))
    assert not memory.recall("Mendip Homes", TODAY + timedelta(days=KEEP_DAYS + 1))


def test_newest_few_only() -> None:
    memory = Memory()
    for n in range(MAX_NOTES + 2):
        note(memory, "Mendip Homes", f"note {n}")
    assert memory.recall("Mendip Homes", TODAY) == ["note 4", "note 3", "note 2"]


def test_forget_removes_everything_about_one_customer() -> None:
    memory = Memory()
    note(memory, "Mendip Homes", "Ask for Dana.")
    memory.propose("Mendip Homes", "Closed on Fridays.", "call", TODAY)
    note(memory, "Aire Plumbing", "Ask for Kofi.")
    assert memory.forget("Mendip Homes") == 2
    assert memory.recall("Mendip Homes", TODAY) == []
    assert memory.recall("Aire Plumbing", TODAY) == ["Ask for Kofi."]


def test_it_survives_a_restart(tmp_path: Path) -> None:
    first = Memory(tmp_path / "notes.db")
    note(first, "Mendip Homes", "Ask for Dana.")
    first.close()
    second = Memory(tmp_path / "notes.db")
    assert second.recall("Mendip Homes", TODAY) == ["Ask for Dana."]
    second.close()


def test_bad_input_is_refused() -> None:
    memory = Memory()
    for text in ("", "   ", "x" * (MAX_CHARS + 1)):
        with pytest.raises(ValueError, match="characters"):
            memory.propose("Mendip Homes", text, "call", TODAY)
    note_id = note(memory, "Mendip Homes", "Ask for Dana.")
    with pytest.raises(ValueError, match="name"):
        memory.approve(note_id, " ")
    assert not memory.approve(note_id, "Someone Else")
    assert not memory.approve(999, "A. Coordinator")
