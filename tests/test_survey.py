"""Core-plan item 7 verify: fixture tree of stamped and unstamped files.

Asserts the two load-bearing rules from SPEC §1 / SCHEMA §2: unstamped is
human and therefore read-only, and an **unparseable stamp is classified
human, never generated** (the fail-safe).
"""

from pathlib import Path

import pytest

from build_harness.survey import SurveyEntry, parse_stamp, survey

STAMP = """\
---
harness:
  generated_by: build-harness/0.1
  run_id: r_9f3c1a7b22de
  generated_at: 2026-07-29T09:14:02Z
  regenerable: true
---

# Generated spec
"""


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    (tmp_path / "SPEC.md").write_text(STAMP)
    (tmp_path / "README.md").write_text("# Hand-written readme\n")
    (tmp_path / "PLAN.md").write_text("---\nharness: [broken\n---\n# mangled stamp\n")
    (tmp_path / "cleanup.todo").write_text("- [ ] tidy\n")
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "design.md").write_text("human notes, no frontmatter\n")
    src = tmp_path / "src"
    src.mkdir()
    (src / "main.py").write_text("print('not a candidate document')\n")
    return tmp_path


def by_path(entries: list[SurveyEntry]) -> dict[str, SurveyEntry]:
    return {e.path: e for e in entries}


def test_stamped_file_is_generated_with_fields_surfaced(tree: Path):
    entry = by_path(survey(tree))["SPEC.md"]
    assert entry.provenance == "generated"
    assert not entry.read_only
    assert entry.stamp == {
        "generated_by": "build-harness/0.1",
        "run_id": "r_9f3c1a7b22de",
        "generated_at": "2026-07-29T09:14:02Z",
        "regenerable": True,
    }


def test_unstamped_file_is_human_and_read_only(tree: Path):
    entries = by_path(survey(tree))
    for path in ("README.md", "cleanup.todo", "docs/design.md"):
        assert entries[path].provenance == "human", path
        assert entries[path].read_only, path
        assert entries[path].stamp is None, path


def test_unparseable_stamp_is_human_never_generated(tree: Path):
    entry = by_path(survey(tree))["PLAN.md"]
    assert entry.provenance == "human"
    assert entry.read_only
    assert entry.stamp is None


def test_non_candidate_files_are_not_inventoried(tree: Path):
    assert "src/main.py" not in by_path(survey(tree))


@pytest.mark.parametrize(
    "text",
    [
        "no frontmatter at all\n",
        "---\nnever closed\nharness:\n  run_id: r_1\n",
        "---\ntitle: something else entirely\n---\n",  # frontmatter, no harness block
        # incomplete: missing generated_at + regenerable
        "---\nharness:\n  generated_by: x\n  run_id: r_1\n---\n",
        # malformed regenerable value
        (
            "---\nharness:\n  generated_by: x\n  run_id: r_1\n"
            "  generated_at: t\n  regenerable: maybe\n---\n"
        ),
        # unknown key inside the harness block
        (
            "---\nharness:\n  generated_by: x\n  run_id: r_1\n"
            "  generated_at: t\n  regenerable: true\n  extra: field\n---\n"
        ),
    ],
)
def test_parse_stamp_fails_safe(text: str):
    assert parse_stamp(text) is None


def test_parse_stamp_accepts_the_schema_example():
    assert parse_stamp(STAMP) is not None
