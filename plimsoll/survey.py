"""SURVEY — mechanical inventory and provenance classification (core-plan #7).

SPEC.md §1: the first thing a run does is inventory candidate documents and
classify each by provenance. It is mechanical — no model call. Provenance is
stamped, not guessed: files the harness writes begin with the SCHEMA.md §2
YAML frontmatter stamp (a ``harness:`` block carrying generated_by / run_id /
generated_at / regenerable). **No stamp means human-authored, which means
read-only**, and the mechanism fails safe: an absent, unparseable, or
incomplete stamp classifies the file as human, never as generated. A run that
cannot tell will not overwrite.

The stamp parser is deliberately a minimal hand-rolled one scoped to exactly
the SCHEMA §2 shape rather than a YAML library: the fail-safe rule makes
strictness a feature — anything the parser does not positively recognize as a
complete, well-formed stamp is human — and it keeps the package free of a
dependency for a four-field fixed schema. INTERPRET (item 8) consumes the
inventory as context and writes stamps this parser accepts.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# Candidate documents, verbatim from SPEC.md §1: SPEC*, PLAN*, README*,
# ROADMAP*, ARCHITECTURE*, docs/, *.todo, CHECKLIST*, ADRs.
ROOT_GLOBS = (
    "SPEC*",
    "PLAN*",
    "README*",
    "ROADMAP*",
    "ARCHITECTURE*",
    "CHECKLIST*",
    "*.todo",
)
# docs/ is inventoried recursively; "ADRs" means the conventional
# architecture-decision-record directories at the root (docs/** already
# covers docs/adr).
RECURSIVE_DIRS = ("docs", "adr", "adrs")

STAMP_FIELDS = ("generated_by", "run_id", "generated_at", "regenerable")


@dataclass(frozen=True)
class SurveyEntry:
    """One inventoried document: relative path, provenance, stamp fields."""

    path: str
    provenance: str  # "human" | "generated"
    stamp: dict[str, object] | None  # the harness: block fields, if generated

    @property
    def read_only(self) -> bool:
        """SPEC §1: human-authored means read-only — never edit, never overwrite."""
        return self.provenance == "human"


def parse_stamp(text: str) -> dict[str, object] | None:
    """Parse the SCHEMA.md §2 provenance stamp; None on anything less.

    Recognizes exactly: a ``---`` first line, a ``harness:`` key, an indented
    block of the four stamp fields, a closing ``---``. Any deviation —
    missing delimiter, unknown structure, missing field, malformed value —
    returns None (⇒ human ⇒ read-only). Never raises.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return None  # frontmatter never closed

    front = lines[1:end]
    fields: dict[str, object] = {}
    in_harness = False
    for line in front:
        if not line.strip():
            continue
        if not line.startswith((" ", "\t")):
            in_harness = line.strip() == "harness:"
            continue
        if not in_harness:
            continue
        key, sep, value = line.strip().partition(":")
        if not sep or not key or key not in STAMP_FIELDS:
            return None  # unexpected structure inside the harness block
        value = value.strip()
        if not value:
            return None
        if key == "regenerable":
            if value not in ("true", "false"):
                return None
            fields[key] = value == "true"
        else:
            fields[key] = value

    if any(f not in fields for f in STAMP_FIELDS):
        return None  # incomplete stamp is not a stamp
    return fields


def _classify(path: Path) -> tuple[str, dict[str, object] | None]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return "human", None  # unreadable ⇒ cannot tell ⇒ human
    stamp = parse_stamp(text)
    if stamp is None:
        return "human", None
    return "generated", stamp


def survey(root: Path) -> list[SurveyEntry]:
    """Inventory candidate documents under ``root``, classified by provenance."""
    root = Path(root)
    candidates: set[Path] = set()
    for pattern in ROOT_GLOBS:
        candidates.update(p for p in root.glob(pattern) if p.is_file())
    for dirname in RECURSIVE_DIRS:
        subdir = root / dirname
        if subdir.is_dir():
            candidates.update(p for p in subdir.rglob("*") if p.is_file())

    entries = []
    for path in sorted(candidates):
        provenance, stamp = _classify(path)
        entries.append(
            SurveyEntry(path=str(path.relative_to(root)), provenance=provenance, stamp=stamp)
        )
    return entries
