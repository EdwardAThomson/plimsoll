"""The doc audit against a target that owns its own documents (r_76c07da2dede).

The run: `adopt`-shaped work on a clone of a real vanilla-JS game, four items
dispatched concurrently, every one of them green. 50, 50, 68 and 40 assertions,
`exit_code: 0` throughout. Every one of them was then failed *after* its verify
with

    doc audit: <root>/DEVLOG.md exists without a valid provenance stamp,
    human-authored, read-only

and the run died in eighteen minutes with nothing shipped. The target's
`DEVLOG.md` is a 49KB log its humans have maintained for months. SCHEMA.md §2
makes it read-only and `audit.write_devlog` correctly refuses it. The defect was
that a second check then failed the item for the absence of a stamp the writer
had just been forbidden to write: two contradictory things asked of one file.

`audit.devlog_mentions` had already moved to the `devlog` table at schema v18,
for a neighbouring reason ("it asks the record rather than the rendering"). The
stamp question did not move with it. So the fix is the same move: the per-item
obligation is the row, the rendering is a courtesy, and whose file it is decides
what a refusal means.

- **On a target's tree** (`adopt`, `extend`) the refusal is §2 working. The
  entry is recorded, the item lands, and `run_audit` reports the log the run
  could not keep, so an operator can tell "the harness kept its log" from "the
  harness could not, because you own that file".
- **On the harness's own tree** (`create`) an unstamped `DEVLOG.md` is
  DIVERGENCES.md D7, a defect in this harness, and stays a recorded failure.
  The controls below are named so `-k "adopt and control"` selects them.

None of the four items named a document. Their declared scopes were two files
each under `src/js/modules/` and `test/`, which is why the audit's reach is a
second subject here: it is not narrowed to the item (an audit that only looks
where it was told to look cannot catch what an item failed to declare), it is
narrowed to what the harness authored.
"""

from __future__ import annotations

import subprocess
import threading

import pytest

from plimsoll import audit, isolation, lifecycle, loop
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.survey import parse_stamp
from plimsoll.turn import Usage

RUN_ID = "r_76c07da2dede"
NOW = 1_753_747_200  # 2025-07-29T00:00:00Z
DATE = "2025-07-29"

# The four concurrent items of the run, with their real ids and their declared
# scopes: two files each, neither of them a document.
QUEST = "i_bd08519842b8"
DIALOGUE = "i_59b9f5e86d9e"
FACTION = "i_79b776588076"
ECONOMY = "i_fc68d7bdeed9"
# The seventh item, ordinal 6, whose declared scope *is* DEVLOG.md.
DOCUMENT = "i_4a76b59c38fd"

FOUR = (
    (QUEST, "questManager", "quest"),
    (DIALOGUE, "dialogueManager", "dialogue"),
    (FACTION, "factionManager", "faction"),
    (ECONOMY, "economyManager", "economy"),
)

STATEMENTS = {
    QUEST: (
        "Add src/js/modules/questManager.js (a QuestManager taking `game` in its"
        " constructor, holding all quest state itself) with quest definitions,"
        " prerequisite gating, per-objective progress tracking and an offered to"
        " active to complete state machine"
    ),
    DIALOGUE: (
        "Add src/js/modules/dialogueManager.js (an NPC dialogue manager taking"
        " `game`, owning its own dialogue-tree and per-NPC conversation state)"
        " whose nodes carry condition predicates and effect callbacks"
    ),
    FACTION: (
        "Add src/js/modules/factionManager.js (a faction reputation manager"
        " taking `game`, owning numeric standing per faction) with named"
        " thresholds and a price-modifier function derived from standing"
    ),
    ECONOMY: (
        "Add src/js/modules/economyManager.js (a shop/economy manager taking"
        " `game`, owning shop definitions, finite per-shop stock and per-shop"
        " gold) supporting buy and sell that conserve gold and stock exactly"
    ),
    DOCUMENT: (
        "Document the four new systems: add a dated DEVLOG.md entry naming"
        " questManager, dialogueManager, factionManager and economyManager"
    ),
}

SCOPES = {
    QUEST: ("src/js/modules/questManager.js", "test/questSystem.test.js"),
    DIALOGUE: ("src/js/modules/dialogueManager.js", "test/dialogueSystem.test.js"),
    FACTION: ("src/js/modules/factionManager.js", "test/factionSystem.test.js"),
    ECONOMY: ("src/js/modules/economyManager.js", "test/economySystem.test.js"),
    DOCUMENT: ("DEVLOG.md", "CLAUDE.md", "documentation/"),
}

# The target's own log: the opening of the real 49KB file, unstamped, as a hand
# maintained document is. `parse_stamp` rejects it, which is the whole
# mechanism (SCHEMA.md §2) and the reason nothing here may overwrite it.
HUMAN_DEVLOG = """# Development Log

This is the canonical development log for Modern Rogue: narrative, per-date
notes on what changed and why. Newest entries first. Entries dated before
2026-07-01 were migrated from the former `documentation/developer_log.md`.

## 2026-06-18

Reworked the field-of-view cache so corridors stop re-lighting every step.

## 2026-05-02

Save format v3: inventory stacks carry their own counts.
"""


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def target(tmp_path):
    """A clone-shaped target: source, tests, and a log its humans wrote."""
    root = tmp_path / "roguelike-rpg"
    (root / "src" / "js" / "modules").mkdir(parents=True)
    (root / "test").mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "adopt-doc-audit-test")
    _git(root, "config", "user.email", "adopt@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("# Modern Rogue\n", encoding="utf-8")
    (root / "package.json").write_text('{"name": "modern-rogue"}\n', encoding="utf-8")
    (root / "src" / "js" / "modules" / "player.js").write_text(
        "export class Player {}\n", encoding="utf-8"
    )
    (root / "DEVLOG.md").write_text(HUMAN_DEVLOG, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "the project as its humans left it")
    return root


@pytest.fixture
def state(tmp_path):
    return tmp_path / "state"


def _open_run(state, disposition: str):
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " preset, executor, started_at) VALUES (?, 'extend the game toward an"
            " RPG', 'closed', 'four independent systems, then persistence', ?,"
            " 'faux', 'faux-1', 'full', 'delegate', ?)",
            (RUN_ID, disposition, NOW),
        )
    return conn, events_path(state)


@pytest.fixture
def db(state, request):
    """The run row. Parametrized by disposition where a test needs both."""
    disposition = getattr(request, "param", "extend")
    conn, path = _open_run(state, disposition)
    yield conn, path
    conn.close()


def _mk_item(conn, item_id, *, ordinal=0, parallel=0, verify="true", freeze=True):
    """Insert one item. A frozen closed run takes no further items (db
    trigger), so a test building several freezes on the last one only."""
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, parallel, created_at)"
            " VALUES (?, ?, ?, ?, 'build', 'agent', 'ready', 0, 0, ?, ?)",
            (item_id, RUN_ID, ordinal, STATEMENTS[item_id], parallel, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES (?, ?, ?, 60)",
            (f"v_{item_id[2:]}", item_id, verify),
        )
        for pattern in SCOPES[item_id]:
            conn.execute(
                "INSERT INTO item_scope (item_id, pattern) VALUES (?, ?)",
                (item_id, pattern),
            )
        if freeze:
            conn.execute("UPDATE item SET frozen = 1 WHERE run_id = ?", (RUN_ID,))


def _passing_steps(name: str) -> list:
    return [
        text_response(f"plan: {name}"),
        text_response(f"did: {name}"),
        text_response(f"added {name} and its test file"),
    ]


def _audit_ok() -> list:
    return [tool_call_response([("emit_audit", {"findings": []})])]


def _usage() -> tuple:
    return (
        Usage(prompt_tokens=1, completion_tokens=1, cost_usd=None, model="faux-1"),
    )


class _WritesItsOwnFiles:
    """A delegate-shaped executor: EXECUTE writes the item's declared files.

    Serial items write the real paths; a parallel item writes inside its own
    `parts/<item_id>/` directory, which is the footprint `isolation.scope_of`
    confines it to.
    """

    def __init__(self, *, parallel: bool = False, also=None) -> None:
        self.parallel = parallel
        self.also = also or (lambda root, item_id: None)
        self._lock = threading.Lock()

    def run_step(self, item_id, worktree, payload):
        if payload.step == "EXECUTE":
            base = (
                isolation.part_dir(worktree, item_id) if self.parallel else worktree
            )
            for pattern in SCOPES[item_id]:
                target = base / pattern
                # A directory pattern names no file, and a file that is already
                # there is one a real delegate would edit rather than clobber:
                # `also` is how this one edits it.
                if pattern.endswith("/") or target.exists():
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(f"// {item_id}\n", encoding="utf-8")
            with self._lock:
                self.also(worktree, item_id)
        return loop.StepResult(
            text=f"{payload.step}: {item_id}",
            usages=_usage(),
            tool_calls=0,
            requeries=0,
            transport_retries=0,
        )


def _devlog_rows(conn) -> list[str]:
    return [r[0] for r in conn.execute("SELECT item_id FROM devlog ORDER BY rowid")]


def _audit_findings(path) -> list[dict]:
    return [
        f
        for e in read_events(path)
        if e["type"] == "audit.ran"
        for f in e["data"]["findings"]
    ]


# --- the reconstruction ------------------------------------------------------


class TestAdoptedTargetKeepsItsOwnLog:
    @pytest.mark.parametrize("db", ["adopt", "extend"], indirect=True)
    def test_an_item_whose_scope_names_no_document_lands(self, target, db):
        """r_76c07da2dede's first item, on r_76c07da2dede's target.

        Its declared scope is `src/js/modules/questManager.js` and
        `test/questSystem.test.js`; it never names `DEVLOG.md`. Before the fix
        this reached `done`'s doorstep, passed its verify, and was failed for a
        file it had not touched and was not allowed to touch. Parametrized over
        both dispositions a target's own tree can carry: the run itself recorded
        `extend` (a stamped SPEC.md from its own INTERPRET, so
        `classify_decision` did not say `adopt`), and the reasoning is identical
        for either.
        """
        conn, path = db
        _mk_item(conn, QUEST, verify="test -f src/js/modules/questManager.js")

        state = loop.run_item(
            conn, path, QUEST,
            FauxBackend(script=_passing_steps("questManager")), target,
            now=NOW, executor=_WritesItsOwnFiles(),
        )

        assert state == "done"
        assert [e for e in read_events(path) if e["type"] == "commit.made"]
        # The record landed. The rendering did not, and must not have.
        assert _devlog_rows(conn) == [QUEST]
        assert (target / "DEVLOG.md").read_text(encoding="utf-8") == HUMAN_DEVLOG
        assert parse_stamp(HUMAN_DEVLOG) is None
        # The item's own work is in HEAD, and the operator's log is not.
        committed = _git(target, "show", "--name-only", "--format=", "HEAD").split()
        assert "DEVLOG.md" not in committed
        assert "src/js/modules/questManager.js" in committed

    def test_the_four_concurrent_items_all_land(self, target, db, pinned_capacity):
        """The run's own shape: four items in one batch, one shared human log.

        Each passes its verify and each in turn reaches the DEVLOG record while
        holding the landing barrier, so each meets the same refusal. All four
        land, and the four entries are in the table in the order they finished.
        (The real items also wrote outside their part directories, which is a
        separate matter and not this defect.)
        """
        conn, path = db
        for ordinal, (item_id, module, _prefix) in enumerate(FOUR):
            _mk_item(
                conn, item_id, ordinal=ordinal, parallel=1,
                verify=f"test -f parts/{item_id}/src/js/modules/{module}.js",
                freeze=(ordinal == len(FOUR) - 1),
            )

        status = lifecycle.run_loop(
            conn, path, RUN_ID, FauxBackend(script=_audit_ok()), target,
            now=NOW, max_parallel=4, control_root=target,
            executor=_WritesItsOwnFiles(parallel=True),
        )

        assert status in {"goal_verified", "goal_unverified"}
        states = dict(
            conn.execute("SELECT id, state FROM item WHERE run_id = ?", (RUN_ID,))
        )
        assert states == {item_id: "done" for item_id, _, _ in FOUR}
        assert sorted(_devlog_rows(conn)) == sorted(item_id for item_id, _, _ in FOUR)
        assert (target / "DEVLOG.md").read_text(encoding="utf-8") == HUMAN_DEVLOG

    def test_the_plan_item_that_writes_the_targets_devlog_lands(self, target, db):
        """The contradiction inside the frozen checklist, resolved.

        Item #6 of this run declares `DEVLOG.md` in its scope and its statement
        is to add a dated entry to it. The audit calls the same file read-only.
        Both are wanted on an adopted target and both now happen: the *delegate*
        appends to the operator's file, which is the operator's own tool writing
        the operator's own document, and the *harness* still refuses to
        regenerate it from the table. The frozen plan is not touched, and the
        item that was unrunnable becomes runnable.
        """
        conn, path = db

        def append_entry(root, item_id):
            log = root / "DEVLOG.md"
            log.write_text(
                log.read_text(encoding="utf-8")
                + "\n## 2026-08-04\n\nFour new systems: questManager,"
                " dialogueManager, factionManager, economyManager.\n",
                encoding="utf-8",
            )

        _mk_item(conn, DOCUMENT, verify="grep -q questManager DEVLOG.md")

        state = loop.run_item(
            conn, path, DOCUMENT,
            FauxBackend(script=_passing_steps("the four systems")), target,
            now=NOW, executor=_WritesItsOwnFiles(also=append_entry),
        )

        assert state == "done"
        log = (target / "DEVLOG.md").read_text(encoding="utf-8")
        assert log.startswith(HUMAN_DEVLOG)  # the human's months are all still there
        assert "questManager" in log
        assert parse_stamp(log) is None  # still theirs, still unstamped
        assert _devlog_rows(conn) == [DOCUMENT]


# --- what the operator is told ------------------------------------------------


class TestTheOperatorCanTellWhichHappened:
    """"The harness kept its log" and "the harness could not, because you own
    that file" must not look the same from outside. The second is reported
    through the channel SPEC.md §3 already uses for everything a run owes."""

    def test_the_audit_reports_the_log_it_could_not_keep(self, target, db):
        conn, path = db
        _mk_item(conn, QUEST, verify="test -f src/js/modules/questManager.js")
        loop.run_item(
            conn, path, QUEST,
            FauxBackend(script=_passing_steps("questManager")), target,
            now=NOW, executor=_WritesItsOwnFiles(),
        )

        count = audit.run_audit(
            conn, path, RUN_ID, target, backend=None, model="faux-1", now=NOW
        )

        assert count == 1
        (finding,) = _audit_findings(path)
        assert finding["question"] == audit.AUDIT_QUESTIONS[0]
        assert "carries no harness stamp" in finding["finding"]
        assert "read-only" in finding["finding"]
        assert QUEST in finding["finding"]
        # BLOCKED.md is where an operator reads what the run owes (SPEC.md §3).
        blocked = (target / "BLOCKED.md").read_text(encoding="utf-8")
        assert f"## Doc audit — {DATE}" in blocked
        assert "devlog table and not in that file" in blocked

    def test_a_run_that_kept_its_log_reports_no_such_finding(self, target, db):
        """The pair to the test above, and the one that gives it meaning. Same
        adopted target, same code path, except that the log at the root is the
        harness's own stamped rendering. The file is written, the audit finds
        nothing, and BLOCKED.md is never created."""
        conn, path = db
        (target / "DEVLOG.md").unlink()
        _mk_item(conn, QUEST, verify="test -f src/js/modules/questManager.js")
        loop.run_item(
            conn, path, QUEST,
            FauxBackend(script=_passing_steps("questManager")), target,
            now=NOW, executor=_WritesItsOwnFiles(),
        )

        count = audit.run_audit(
            conn, path, RUN_ID, target, backend=None, model="faux-1", now=NOW
        )

        assert count == 0
        assert _audit_findings(path) == []
        assert parse_stamp((target / "DEVLOG.md").read_text(encoding="utf-8"))
        assert QUEST in (target / "DEVLOG.md").read_text(encoding="utf-8")
        assert not (target / "BLOCKED.md").exists()

    def test_target_owns_devlog_asks_the_stamp_and_nothing_else(self, target):
        """The predicate both halves now share, so they cannot drift apart the
        way the writer and the gate did between v18 and this run."""
        assert audit.target_owns_devlog(target) is True
        (target / "DEVLOG.md").unlink()
        assert audit.target_owns_devlog(target) is False  # absent is ours to make
        (target / "DEVLOG.md").write_text("   \n", encoding="utf-8")
        assert audit.target_owns_devlog(target) is False  # blank likewise
        (target / "DEVLOG.md").write_bytes(b"\xff\xfe not text at all")
        assert audit.target_owns_devlog(target) is True  # unreadable is not ours


# --- controls: `create` must not get weaker ----------------------------------


class TestCreateRunControls:
    """`-k "adopt and control"` selects these. Each fails if the change above is
    too permissive, and the first is the one that matters most."""

    @pytest.mark.parametrize("db", ["create"], indirect=True)
    def test_control_a_create_run_that_does_not_record_its_entry_still_fails(
        self, target, db, monkeypatch
    ):
        """SPEC.md §3's structural obligation, untouched: COMMIT does not
        complete unless the item's entry is in the `devlog` table. With the
        recorder disabled the item takes an ordinary recorded failure and
        nothing is committed. The rendering was never the gate; the record is,
        and excusing a refused rendering must not excuse a missing row."""
        conn, path = db
        (target / "DEVLOG.md").unlink()
        _mk_item(conn, QUEST, verify="test -f src/js/modules/questManager.js")
        monkeypatch.setattr(audit, "record_devlog", lambda *a, **k: None)

        state = loop.run_item(
            conn, path, QUEST,
            FauxBackend(script=_passing_steps("questManager")), target,
            now=NOW, executor=_WritesItsOwnFiles(),
        )

        assert state == "ready"  # first failure: back to ready for the retry
        (outcome, error) = conn.execute(
            "SELECT outcome, error FROM attempt WHERE item_id = ?", (QUEST,)
        ).fetchone()
        assert outcome == "failed"
        assert error == "doc audit: item id missing from DEVLOG.md"
        assert not [e for e in read_events(path) if e["type"] == "commit.made"]
        assert _devlog_rows(conn) == []

    @pytest.mark.parametrize("db", ["create"], indirect=True)
    def test_control_a_create_run_still_fails_on_an_unstamped_devlog(
        self, target, db
    ):
        """DIVERGENCES.md D7, still loud. On a `create` run the root is the
        harness's own, so a `DEVLOG.md` its own parser rejects means this
        harness wrote a file its own reader refuses. That is a defect here, not
        a fact about somebody's project, and it must still fail the item."""
        conn, path = db
        _mk_item(conn, QUEST, verify="test -f src/js/modules/questManager.js")

        state = loop.run_item(
            conn, path, QUEST,
            FauxBackend(script=_passing_steps("questManager")), target,
            now=NOW, executor=_WritesItsOwnFiles(),
        )

        assert state == "ready"
        (outcome, error) = conn.execute(
            "SELECT outcome, error FROM attempt WHERE item_id = ?", (QUEST,)
        ).fetchone()
        assert outcome == "failed"
        assert "human-authored, read-only" in error
        assert not [e for e in read_events(path) if e["type"] == "commit.made"]

    def test_control_the_record_is_still_required_on_an_adopted_target(
        self, target, db, monkeypatch
    ):
        """The excuse is exactly one thing wide. An adopted target excuses the
        *rendering*; it excuses nothing about the row, and an item that does not
        record its entry fails on an adopted target as it does on the harness's
        own."""
        conn, path = db
        _mk_item(conn, QUEST, verify="test -f src/js/modules/questManager.js")
        monkeypatch.setattr(audit, "record_devlog", lambda *a, **k: None)

        state = loop.run_item(
            conn, path, QUEST,
            FauxBackend(script=_passing_steps("questManager")), target,
            now=NOW, executor=_WritesItsOwnFiles(),
        )

        assert state == "ready"
        (error,) = conn.execute(
            "SELECT error FROM attempt WHERE item_id = ?", (QUEST,)
        ).fetchone()
        assert error == "doc audit: item id missing from DEVLOG.md"

    def test_control_a_missing_run_row_reads_as_the_harness_s_own(self, db):
        """`harness_owns_documents` fails safe. A run it cannot find answers
        True, so an unknown tree keeps D7's alarm rather than silencing it."""
        conn, _ = db
        assert audit.harness_owns_documents(conn, RUN_ID) is False  # extend
        assert audit.harness_owns_documents(conn, "r_000000000000") is True
