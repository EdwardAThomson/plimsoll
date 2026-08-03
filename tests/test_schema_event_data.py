"""SCHEMA.md §3 declares the `data` keys the writers actually emit.

§3's event table is the contract every consumer reads against, and rule 3 —
match on fields, never on whole strings — only means something if the fields
are written down. Two ways it goes stale, both silent:

- a **new event type** whose row is never added, so the stream carries records
  the document does not admit;
- an **existing type gaining a key**, where the code is right, the document is
  right about everything it says, and the new key is simply absent. That is
  what happened to `run.started`: `capacity` was pinned into its `data` and §3
  described seven-eighths of the payload.

The document's standing rule is that a row is amended by a dated note beside
it rather than by rewriting the row, so these look for the key anywhere in §3
rather than in the table row alone. That is the right granularity: what a
consumer needs is that the key is documented somewhere they will read, not
which paragraph carries it.

Checked against the code rather than against a second hand-written list —
`capacity.Capacity.pinned()` is called, not transcribed, so a key added there
and not here fails rather than passing quietly.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from plimsoll import capacity
from plimsoll.db import EVENT_TYPES

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA = REPO_ROOT / "docs" / "SCHEMA.md"


def _section_3() -> str:
    """§3, from its heading to the next `## ` or the end of the file.

    §3 is the last section today; sliced rather than reading the whole document
    so a key that only appears in §1 (`model`, `ceiling_unit`) cannot satisfy an
    assertion about the event stream's payload.
    """
    text = SCHEMA.read_text(encoding="utf-8")
    start = text.index("## 3. Event stream")
    rest = text.find("\n## ", start + 1)
    return text[start:] if rest == -1 else text[start:rest]


def _undeclared(keys, section: str) -> list[str]:
    """Which of *keys* §3 never names. Empty means fully declared.

    Shared by the assertions and by their control, so the control exercises
    the same checker the tests trust rather than a parallel one that could be
    wrong in the same direction.
    """
    return [key for key in keys if f"`{key}`" not in section and key not in section]


def test_run_started_declares_every_capacity_fact_it_pins():
    """The gap this closes: `capacity` reached the stream and not the document.

    `pinned()` is called rather than its keys retyped, so this fails the day a
    reading is added to the payload and not to §3.
    """
    section = _section_3()
    facts = capacity.probe().pinned()
    assert facts, "pinned() returns the run-start record, not an empty dict"
    assert "capacity" in section
    assert _undeclared(facts, section) == []


def test_every_registered_event_type_is_named_in_section_3():
    """§3 is the registry's document half; `db.EVENT_TYPES` is its code half.

    The comment on `EVENT_TYPES` says the two are kept in step and four types
    once ran ahead of the document for weeks. This is that claim, asserted.
    """
    section = _section_3()
    assert _undeclared(EVENT_TYPES, section) == []


@pytest.mark.parametrize(
    "key", ("attempts", "problems", "refusals", "ceiling", "capacity")
)
def test_the_keys_this_run_added_are_declared(key):
    """`plan.refused`'s three, plus the two `run.started` keys beside them."""
    assert f"`{key}`" in _section_3()


def test_a_key_the_document_omits_is_reported_control():
    """The control: the same checker, over a document missing what it looks for.

    A checker that returned an empty list whatever it was given would satisfy
    every assertion above while proving nothing, which is the failure mode §3's
    own note on `audit.ran` names — a check that reports nothing looks exactly
    like all-clear.
    """
    section = _section_3()
    assert _undeclared(["memory_available_mb"], section) == []
    assert _undeclared(["a_reading_no_probe_has_ever_taken"], section) == [
        "a_reading_no_probe_has_ever_taken"
    ]
    # And over a document that says nothing at all, every key is reported.
    assert _undeclared(["cpus", "headroom_mb"], "") == ["cpus", "headroom_mb"]
