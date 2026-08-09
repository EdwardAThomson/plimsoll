"""What the harness did wrong once an item's verify exited 2.

Run `r_d8fd827fa511` (2026-08-03) built four shell filters serially. Its
verifies used bash process substitution and ran under `/bin/sh`, which on that
box is dash, so all three remaining verifies died on `<(` before asserting
anything. Dash exits 2 on a parse error. That cause is somebody else's fix; it
is also incidental, because every defect below is downstream of exit 2 and
would recur with any command the shell cannot run.

Four of them, all visible in that run's `state.db`:

1. **An unrunnable command was filed as a dischargeable one.** Exit 2 is
   SPEC.md §3 rule 1, so the loop parked the three items `blocked(sticky)`
   with `owed` set to the unparseable command and BLOCKED.md presenting it
   under "Parked" as something to go and do. It cannot be done: nobody can run
   `diff <(a) <(b)` to 0 in a shell that cannot parse `<(`.
2. **`ended_at` came from a frozen clock.** All three abandoned attempts
   recorded `ended_at = 1785769543`, which is item 0's `started_at` (the
   run-level `now`, bound once and threaded down), while `started_at` came from
   the live clock. `wall_ms` of -83000, -949000 and -1531000.
3. **Three opus sessions were missing from cost accounting.** `cost_usd`,
   `input_tokens` and `output_tokens` were NULL on all three, against roughly
   thirty-five minutes of model work, and the §5 ceiling reads those columns.
4. **The parked items' deliverables were left in the run root.** Six untracked
   files. Item 9 of that checklist declared the scope `filters/*.py,
   tests/*.py`, so the next item's `git add -A` would have committed three
   parked items' work under its own name.

The controls carry as much weight as the positives. A genuine unmet
precondition (an absent API key, an absent binary, a service that is not up)
must still park sticky with a dischargeable `owed` and must still leave
`consecutive_failures` at 0. That is SPEC.md §3 rule 1 and it is right; the fix
is to stop pretending the other case is it.
"""

from __future__ import annotations

import json
import subprocess

import pytest

from plimsoll import loop
from plimsoll.db import open_db
from plimsoll.events import events_path
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.survey import parse_stamp

RUN_ID = "r_1234567890ab"
ITEM = "i_aaaaaaaaaaaa"
NEXT_ITEM = "i_bbbbbbbbbbbb"

# The run-level `now`, frozen once in `lifecycle` and threaded into `run_item`.
NOW = 1_753_747_200
# Where the live clock is, in the tests that give `run_item` one. Deliberately
# far ahead of NOW: every timestamp below is unambiguously one or the other.
LIVE = NOW + 90_000

# Unparseable in every shell the harness could plausibly be given: dash, bash,
# zsh and busybox ash all refuse it, and all of them exit 2 doing so, which is
# the whole coincidence that produced defect 1.
UNPARSEABLE = "if ;"


@pytest.fixture
def repo(tmp_path):
    """A tmp git repo with its own identity, never the global config's."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "park-path-test")
    _git(root, "config", "user.email", "park-path-test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


@pytest.fixture
def db(tmp_path):
    """State store in a sibling dir, so `git add -A` never sweeps it up."""
    state = tmp_path / "state"
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'closed', 'build the thing', 'create',"
            " 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(state)
    conn.close()


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _item(conn, item_id=ITEM, *, ordinal=0, verify, statement="write out.txt",
          negative_control=None, freeze=True):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, ?, ?, 'build', 'agent', 'ready', 0, 0, ?)",
            (item_id, RUN_ID, ordinal, statement, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, negative_control, timeout_s)"
            " VALUES (?, ?, ?, ?, 60)",
            (f"v_{item_id}_0", item_id, verify, negative_control),
        )
        if freeze:
            conn.execute("UPDATE item SET frozen = 1 WHERE run_id = ?", (RUN_ID,))


def _attempt(conn, item_id=ITEM):
    cur = conn.cursor()
    cur.row_factory = lambda c, r: {d[0]: v for d, v in zip(c.description, r, strict=True)}
    return cur.execute(
        "SELECT * FROM attempt WHERE item_id = ? ORDER BY seq DESC LIMIT 1", (item_id,)
    ).fetchone()


def _blocked_row(conn, item_id=ITEM):
    return conn.execute(
        "SELECT state, block_kind, block_reason, consecutive_failures"
        " FROM item WHERE id = ?",
        (item_id,),
    ).fetchone()


def _events(path, kind):
    return [
        json.loads(line)["data"]
        for line in path.read_text(encoding="utf-8").splitlines()
        if json.loads(line)["type"] == kind
    ]


def _two_steps(*, cost_usd=0.0, prompt_tokens=10, completion_tokens=5):
    """PREPARE note + EXECUTE note: enough to reach the verify, spending both."""
    priced = dict(
        cost_usd=cost_usd,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        model="opus",
    )
    return FauxBackend(
        script=[text_response("note", **priced), text_response("did nothing", **priced)]
    )


def _writes(path_, content="built\n"):
    """PREPARE, EXECUTE writing one file, its reply, COMMIT: the whole item."""
    return FauxBackend(
        script=[
            text_response(f"note: write {path_}"),
            tool_call_response([("write_file", {"path": path_, "content": content})]),
            text_response(f"wrote {path_}"),
            text_response(f"summary: {path_} added"),
        ]
    )


def _ticking_clock(start=LIVE, step=1):
    """A live clock, monotonic and cheap, wholly unrelated to the frozen `now`.

    A counter rather than `time.time` because the assertions below are about
    *which* clock a column came from, and a real one would make them a race.
    """
    state = {"t": start}

    def now() -> int:
        state["t"] += step
        return state["t"]

    return now


# --- defect 1: an unrunnable command is not a chore --------------------------


def test_a_verify_the_shell_cannot_run_parks_with_nothing_owed(repo, db):
    """The `r_d8fd827fa511` shape, end to end through `run_item`.

    Everything an operator can reach has to stop calling this a chore: the
    `blocked.raised` event's `owed`, the item's `block_reason`, and BLOCKED.md,
    which is the artifact SPEC.md §7 sends them to and the only one that
    survives an unreadable database.
    """
    conn, path = db
    _item(conn, verify=UNPARSEABLE, statement="compare against the system tool")

    state = loop.run_item(conn, path, ITEM, _two_steps(), repo, now=NOW)

    assert state == "blocked"
    item_state, kind, reason, failures = _blocked_row(conn)
    assert (item_state, kind) == ("blocked", "sticky")
    # Nothing is owed, because there is nothing an operator can run to 0.
    raised = _events(path, "blocked.raised")
    assert raised[-1]["owed"] is None
    # And the reason says which of the two parks this is, in the shell's own
    # words, so the operator is not left to guess what "unrunnable" meant.
    assert "verify unrunnable" in reason
    assert "Syntax error" in reason or "syntax error" in reason
    assert UNPARSEABLE in reason
    assert "preconditions unmet" not in reason
    # Still not a failure the counter sees: the item's work was never judged.
    assert failures == 0
    assert _attempt(conn)["outcome"] == "abandoned"

    text = (repo / "BLOCKED.md").read_text(encoding="utf-8")
    assert "verify unrunnable" in text
    assert "- block_kind: sticky" in text
    assert parse_stamp(text) is not None


def test_control_a_real_unmet_precondition_is_never_called_unrunnable(repo, db):
    """SPEC.md §3 rule 1, unchanged, and the half that must not be collapsed.

    An absent API key exits 2 without the shell complaining about anything. It
    is a fact about the world, the world can change, and the command is exactly
    what to run to find out whether it has. This is the behaviour the fix is
    defined against: if it moved, the fix would have replaced one wrong park
    with another.
    """
    conn, path = db
    _item(
        conn,
        verify='test -n "$PARK_PATH_FAKE_KEY" || exit 2',
        statement="needs an API key",
    )

    state = loop.run_item(conn, path, ITEM, _two_steps(), repo, now=NOW)

    assert state == "blocked"
    item_state, kind, reason, failures = _blocked_row(conn)
    assert (item_state, kind) == ("blocked", "sticky")
    assert "preconditions unmet (exit 2)" in reason
    assert "unrunnable" not in reason
    raised = _events(path, "blocked.raised")
    assert raised[-1]["owed"] == 'test -n "$PARK_PATH_FAKE_KEY" || exit 2'
    assert failures == 0, "exit 2 is neither pass nor fail, counter untouched"
    assert _attempt(conn)["outcome"] == "abandoned"
    assert "preconditions unmet" in (repo / "BLOCKED.md").read_text(encoding="utf-8")


def test_a_program_reporting_a_syntax_error_is_the_items_work_not_the_harnesss():
    """The classifier's own boundary, which is where it could do real damage.

    A linter, a compiler or a parser reporting "syntax error" in a file it was
    asked to check is the item's work being judged, and exiting 2 while doing
    so is ordinary. Reading that as "the harness cannot run this check" would
    tell an operator to amend a verify that is working perfectly.
    """
    assert loop.shell_refused_to_run('sh: 1: Syntax error: "(" unexpected') is not None
    assert (
        loop.shell_refused_to_run(
            "/bin/bash: -c: line 1: syntax error near unexpected token `;'"
        )
        is not None
    )
    assert loop.shell_refused_to_run("zsh:1: parse error near `)'") is not None

    assert loop.shell_refused_to_run("") is None
    assert loop.shell_refused_to_run("ANTHROPIC_API_KEY is not set") is None
    assert loop.shell_refused_to_run('  File "x.py", line 1\nSyntaxError: bad') is None
    assert loop.shell_refused_to_run("yamllint: syntax error in conf.yaml") is None


# --- defect 2: the park clock -----------------------------------------------


def test_parkclock_the_exit_2_park_ends_the_attempt_on_the_live_clock(repo, db):
    """`ended_at` before `started_at`, three times in one run.

    `started_at` reads `beat_now`; the park read the run-level frozen `now`,
    which in `r_d8fd827fa511` was item 0's start, hours earlier. The three
    parked attempts recorded `wall_ms` of -83000, -949000 and -1531000: a
    quarter of an hour of work each, on record as having finished before it
    began. `wall_ms` is also §5's unit on a subscription backend, so the
    ceiling was reading it too.
    """
    conn, path = db
    _item(conn, verify=UNPARSEABLE)

    loop.run_item(
        conn, path, ITEM, _two_steps(), repo, now=NOW, clock=_ticking_clock()
    )

    row = _attempt(conn)
    assert row["started_at"] >= LIVE, "the live clock is what starts an attempt"
    assert row["ended_at"] != NOW, "the frozen run-level `now` is not an ending"
    assert row["ended_at"] >= row["started_at"], "an attempt cannot end before it starts"
    assert row["wall_ms"] > 0


def test_parkclock_control_a_replay_with_no_clock_still_measures_zero(repo, db):
    """The property the live clock must not cost: a closed replay measures 0.

    With `clock=None`, which is every non-live driver and the shape most of
    this suite runs in, `beat_now` *is* the frozen `now`, both ends of the
    subtraction move together, and nothing in a replay is actually elapsing.
    Zero is the honest answer there; the bug was never "reads a parameter", it
    was "reads a different clock at each end".
    """
    conn, path = db
    _item(conn, verify=UNPARSEABLE)

    loop.run_item(conn, path, ITEM, _two_steps(), repo, now=NOW)

    row = _attempt(conn)
    assert (row["started_at"], row["ended_at"]) == (NOW, NOW)
    assert row["wall_ms"] == 0


def test_parkclock_the_precondition_park_and_the_gate_halt_read_it_too(repo, db):
    """The same bug's other instances, since it had already had two.

    The hazard was named in `run_item`'s comment above `item_started` and
    fixed there for `started_at` alone. Every ending that writes a time on an
    attempt now reads `beat_now`, so there is no longer a `now` for a caller
    to hand in wrong. Checked here on the two that still took one: the
    ordinary exit-2 park, and the gate halt for a negative control that passed.
    """
    conn, path = db
    _item(conn, verify="exit 2", freeze=False)
    # A verify whose negative control also passes: the verify is lying, the
    # gate halts, and that ending wrote the frozen `now` as well.
    _item(conn, NEXT_ITEM, ordinal=1, verify="true", negative_control="true")

    loop.run_item(
        conn, path, ITEM, _two_steps(), repo, now=NOW, clock=_ticking_clock()
    )
    parked = _attempt(conn)
    assert parked["wall_ms"] > 0 and parked["ended_at"] != NOW

    loop.run_item(
        conn, path, NEXT_ITEM, _two_steps(), repo, now=NOW, clock=_ticking_clock()
    )
    halted = _attempt(conn, NEXT_ITEM)
    assert halted["outcome"] == "failed"
    assert halted["wall_ms"] > 0 and halted["ended_at"] != NOW


# --- defect 3: a parked attempt spent real money ----------------------------


def test_a_parked_attempt_records_what_it_spent(repo, db):
    """Three opus sessions, roughly thirty-five minutes, accounted as NULL.

    `release` and the tick had always been handed the attempt's usage; the
    recorders that park had never been handed any, so they wrote the four
    accounting columns as NULL. A run that parks often understates its spend by
    everything it parked, and the §5 ceiling reads the same columns.
    """
    conn, path = db
    _item(conn, verify=UNPARSEABLE)

    loop.run_item(
        conn,
        path,
        ITEM,
        _two_steps(cost_usd=0.5, prompt_tokens=1000, completion_tokens=40),
        repo,
        now=NOW,
    )

    row = _attempt(conn)
    assert row["cost_usd"] == pytest.approx(1.0), "two steps at $0.50 each"
    assert row["input_tokens"] == 2000
    assert row["output_tokens"] == 80
    assert row["model_served"] == "opus"


def test_a_precondition_park_and_a_failed_attempt_are_accounted_the_same_way(repo, db):
    """The other recorders on the same tail, since the defect was theirs too.

    An attempt that parks on a real unmet precondition, and one that rides the
    §3 breaker on a plain failed verify, each cost exactly what a successful
    attempt costs. Nothing about how an attempt ended changes what it spent.
    """
    conn, path = db
    _item(conn, verify="exit 2", freeze=False)
    _item(conn, NEXT_ITEM, ordinal=1, verify="false")

    loop.run_item(
        conn, path, ITEM, _two_steps(cost_usd=0.25), repo, now=NOW
    )
    assert _attempt(conn)["cost_usd"] == pytest.approx(0.5)

    loop.run_item(
        conn, path, NEXT_ITEM, _two_steps(cost_usd=0.25), repo, now=NOW
    )
    failed = _attempt(conn, NEXT_ITEM)
    assert failed["outcome"] == "failed"
    assert failed["cost_usd"] == pytest.approx(0.5)


def test_an_unmetered_backend_still_records_null_rather_than_a_zero(repo, db):
    """The other half of SCHEMA.md's rule, which the fix must not trample.

    A subscription backend reports no cost. NULL says "not metered"; 0.0 would
    say "this attempt was free", which is false and which `bounds.py`'s
    `IS NOT NULL` sums would then count.
    """
    conn, path = db
    _item(conn, verify=UNPARSEABLE)

    loop.run_item(conn, path, ITEM, _two_steps(cost_usd=None), repo, now=NOW)

    assert _attempt(conn)["cost_usd"] is None


# --- defect 4: a parked item leaves nothing behind --------------------------


def _untracked(root):
    return sorted(
        line[3:]
        for line in _git(root, "status", "--porcelain").splitlines()
        if line.startswith("??")
    )


def test_a_parked_items_work_does_not_stay_in_the_run_root(repo, db):
    """`r_d8fd827fa511` left six files untracked in its run root.

    `repo.transfer` applies the item's diff before the verify runs, and the
    exit-2 park returns before both the commit and the `_verify_artifacts`
    cleanup, so the work stayed. What survives is BLOCKED.md, which the park
    wrote and the rollback must put back: the operator is being sent to it.
    """
    conn, path = db
    _item(conn, verify=UNPARSEABLE)

    state = loop.run_item(conn, path, ITEM, _writes("filters/wc.py"), repo, now=NOW)

    assert state == "blocked"
    assert not (repo / "filters" / "wc.py").exists()
    assert _untracked(repo) == ["BLOCKED.md"]
    assert _git(repo, "status", "--porcelain", "--untracked-files=no") == ""
    # The report survived a rollback that runs after it was written.
    text = (repo / "BLOCKED.md").read_text(encoding="utf-8")
    assert "verify unrunnable" in text and parse_stamp(text) is not None


def test_a_later_items_commit_cannot_contain_a_parked_items_work(repo, db):
    """The corruption the rollback exists to prevent, in its own shape.

    LATER.md: "a serial item's rejected diff is left in the tree for the next
    item to commit". The next item's `git add -A` takes the whole tree, so the
    parked item's file lands in a commit that cites another item, with that
    item's receipt attesting to a tree it did not produce. One item, one
    commit (SPEC.md §9) is the rule being broken, and no later audit can
    unpick it.
    """
    conn, path = db
    _item(conn, verify=UNPARSEABLE, statement="write filters/wc.py", freeze=False)
    _item(conn, NEXT_ITEM, ordinal=1, verify="test -f filters/cut.py",
          statement="write filters/cut.py")

    assert loop.run_item(
        conn, path, ITEM, _writes("filters/wc.py"), repo, now=NOW
    ) == "blocked"
    assert loop.run_item(
        conn, path, NEXT_ITEM, _writes("filters/cut.py"), repo, now=NOW
    ) == "done"

    committed = _git(repo, "show", "--name-only", "--format=", "HEAD").split()
    assert "filters/cut.py" in committed
    assert "filters/wc.py" not in committed, "one item, one commit (SPEC.md §9)"


def test_control_a_human_authored_blocked_md_survives_the_rollback(repo, db):
    """The rollback is the inverse of the landing, not a reset to HEAD.

    `reset_worktree` is `git reset --hard` plus `git clean -fd`, and the run
    root legitimately holds untracked files this item did not write: an
    operator's own BLOCKED.md is the live one, since `audit._append_blocked`
    puts doc-audit findings in an unstamped file that the writer is then
    obliged to refuse. Rolling back to HEAD would delete it, which is a worse
    fault than the one being fixed. The park still lands: the item row and the
    `blocked.raised` event are the durable record.
    """
    conn, path = db
    _item(conn, verify=UNPARSEABLE)
    (repo / "BLOCKED.md").write_text("# my own notes\n", encoding="utf-8")
    (repo / "operator-scratch.txt").write_text("mine\n", encoding="utf-8")

    state = loop.run_item(conn, path, ITEM, _writes("filters/wc.py"), repo, now=NOW)

    assert state == "blocked"
    assert (repo / "BLOCKED.md").read_text(encoding="utf-8") == "# my own notes\n"
    assert (repo / "operator-scratch.txt").read_text(encoding="utf-8") == "mine\n"
    assert not (repo / "filters" / "wc.py").exists()
    assert _blocked_row(conn)[:2] == ("blocked", "sticky")


def test_a_transport_abandon_still_leaves_its_work_for_the_retry(repo, db):
    """SPEC.md §4's exception, which the rollback must not touch.

    Transport exhaustion abandons with release semantics and *lands on
    purpose*: the model's written work is the state the retry resumes, and
    wiping it is the bug §4 names. It returns from the work phase, where
    nothing has landed through `_land_phase`, so it never reaches the rollback
    Checked here rather than reasoned about, because the two paths are one
    `finally` apart.
    """
    from plimsoll.turn import TransientBackendError

    conn, path = db
    _item(conn, verify="test -f half.txt")

    class Exhausts:
        """EXECUTE writes, then the backend is still down past the ladder."""

        def __init__(self):
            self.steps = 0

        def run_step(self, item_id, worktree, payload):
            from plimsoll.step import StepResult

            self.steps += 1
            if payload.step == "EXECUTE":
                (worktree / "half.txt").write_text("half\n", encoding="utf-8")
                raise TransientBackendError("backend down")
            return StepResult(
                text="note", tool_calls=0, requeries=0, transport_retries=0, usages=()
            )

    state = loop.run_item(
        conn, path, ITEM, backend=None, root=repo, now=NOW, executor=Exhausts()
    )

    assert state == "transport_exhausted"
    assert (repo / "half.txt").read_text(encoding="utf-8") == "half\n"
