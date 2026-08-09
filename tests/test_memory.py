"""The memory store (SPEC.md §6, schema v22): probe / observation / memo.

Follows `docs/PARALLEL-BUILD.md:595-609`'s two rules: every acceptance test
below names the control that makes it falsifiable, and — because this
project's own failure mode is unreachable machinery — the reprobe call sites
and the payload/delegate reach are exercised from the surface a real caller
starts at in `tests/test_memory_wiring.py`, not only as unit tests of the
index-building function here.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from plimsoll import memory, safety
from plimsoll.db import open_db
from plimsoll.events import events_path, read_events
from plimsoll.executor import DelegateExecutor
from plimsoll.interpret import RefusingHumanOverwrite
from plimsoll.payload import PinnedContext, assemble_payload
from plimsoll.survey import parse_stamp

RUN_ID = "r_1234567890ab"
OTHER_RUN_ID = "r_ababababab00"
NOW = 1_753_747_200
LATER = NOW + 3600
GENERATED_AT = "2026-08-04T00:00:00Z"


@pytest.fixture
def conn(tmp_path):
    c = open_db(tmp_path)
    with c:
        c.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'closed', 'g', 'create', 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    yield c
    c.close()


@pytest.fixture
def two_runs(conn):
    """A second run row sharing the same database, started later.

    Mirrors what actually happens when `plimsoll run` is invoked twice against
    the same directory: `state.db` lives under the target repository and the
    second invocation shares it (see `plimsoll/memory.py`'s module docstring).
    This is the fixture the Docker-replay test and the "prior run never
    renders as fact" test both need.
    """
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'closed', 'g', 'create', 'faux', 'faux-1', ?)",
            (OTHER_RUN_ID, LATER),
        )
    return conn


def _bindir(tmp_path, name: str) -> Path:
    """A directory holding one real, present executable named `name`."""
    d = tmp_path / "bin"
    d.mkdir(exist_ok=True)
    exe = d / name
    exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    exe.chmod(0o755)
    return d


# The probe's binary is a name no machine can already carry, so "absent" is a
# fact about the fixture rather than about the box. Naming it `docker` was the
# original sin: this suite ran green on a laptop without docker and failed on a
# machine with it, and D12 exists precisely so a machine fact never freezes
# into a plan.
PROBE_BIN = "plimsoll-probe-9f3c1d"
PROBE_CMD = f"command -v {PROBE_BIN}"


def _absent_env() -> dict:
    """A working PATH that cannot find the probe's binary.

    The real PATH, not a narrowed one. `verify._run_shell` wraps the command in
    `unshare` when `safety.sandbox_available()`, and a PATH holding only a
    fixture directory cannot find `unshare`, so the probe failed to start and
    returned 127. That reads as "absent" and is why the control here used to
    pass while proving nothing.
    """
    return {"PATH": os.environ["PATH"]}


def _present_env(bindir: Path) -> dict:
    """The real PATH with the fixture's directory in front of it.

    Prepended rather than substituted, for the reason `_absent_env` gives.
    """
    return {"PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}


# --- write-boundary guards: the disjoint columns, one layer up -------------


class TestDisjointColumns:
    """§4.2: probe has no body, memo has no command — enforced by the caller
    boundary, mirroring the schema's own disjoint columns one layer closer to
    the writer. Both must raise, not warn (the note's §6 proof #2).

    Every other argument is real (a live connection, a real run id) so the
    ``TypeError`` can only be coming from the one thing under test — the
    unexpected keyword — and not, say, from a ``None`` connection blowing up
    for an unrelated reason. That distinction is not academic: an earlier
    draft of this test passed ``conn=None`` and kept passing even after
    ``register_probe`` was temporarily given a real ``body`` parameter,
    because ``with None:`` itself raises ``TypeError`` and the test could not
    tell the two apart. Caught by deliberately breaking the guard (see the
    build's final report) and fixed by making every other argument valid.
    """

    def test_a_probe_write_with_a_body_is_rejected(self, conn):
        with pytest.raises(TypeError):
            memory.register_probe(  # type: ignore[call-arg]
                conn, scope="run", name="docker", command=PROBE_CMD, body="x"
            )
        # Control: with the extra keyword removed, the identical call succeeds
        # — so the raise above is about the keyword, not about `conn` or any
        # other argument.
        assert memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)

    def test_a_memo_write_with_a_command_is_rejected(self, conn, tmp_path):
        with pytest.raises(TypeError):
            memory.record_memo(  # type: ignore[call-arg]
                conn,
                events_path(tmp_path),
                RUN_ID,
                scope="run",
                kind="decision",
                key="k",
                body="b",
                evidence="e",
                obtained_by="o",
                recorded_at=NOW,
                command="rm -rf /",
            )
        # Control: the identical call without the extra keyword succeeds.
        assert memory.record_memo(
            conn, events_path(tmp_path), RUN_ID, scope="run", kind="decision",
            key="k", body="b", evidence="e", obtained_by="o", recorded_at=NOW,
        )


# --- register_probe ----------------------------------------------------------


class TestRegisterProbe:
    def test_unknown_scope_is_refused(self, conn):
        with pytest.raises(memory.UnknownScope):
            memory.register_probe(conn, scope="galaxy", name="docker", command=PROBE_CMD)

    def test_registering_twice_updates_the_command_rather_than_duplicating(self, conn):
        pid1 = memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)
        pid2 = memory.register_probe(conn, scope="run", name="docker", command="which docker")
        assert pid1 == pid2
        (count,) = conn.execute("SELECT COUNT(*) FROM probe").fetchone()
        assert count == 1
        (command,) = conn.execute(
            "SELECT command FROM probe WHERE id = ?", (pid1,)
        ).fetchone()
        assert command == "which docker"


# --- record_memo: evidence discipline ---------------------------------------


class TestRecordMemo:
    def _memo(self, conn, tmp_path, **overrides):
        kwargs = dict(
            scope="project",
            kind="decision",
            key="containerisation",
            body="containerisation is out of scope for this project",
            evidence="docker absent at run start, see probe 'docker'",
            obtained_by="environment probe at run start",
            recorded_at=NOW,
        )
        kwargs.update(overrides)
        return memory.record_memo(conn, events_path(tmp_path), RUN_ID, **kwargs)

    def test_a_well_formed_memo_lands(self, conn, tmp_path):
        mid = self._memo(conn, tmp_path)
        assert mid.startswith("m_")
        row = conn.execute("SELECT scope, kind, key FROM memo WHERE id = ?", (mid,)).fetchone()
        assert row == ("project", "decision", "containerisation")

    def test_a_memo_emits_memo_recorded(self, conn, tmp_path):
        """Schema v30: the stream carries the identity, the row the words.
        Before this, a memo was the one durable write invisible to the
        stream a watcher audits (review feedback, 2026-08-08, item 7)."""
        self._memo(conn, tmp_path)
        events = [
            e for e in read_events(events_path(tmp_path)) if e["type"] == "memo.recorded"
        ]
        assert len(events) == 1
        assert events[0]["data"] == {
            "scope": "project",
            "kind": "decision",
            "key": "containerisation",
        }
        assert events[0]["item_id"] is None

    def test_a_refused_memo_emits_nothing(self, conn, tmp_path):
        """Negative control: the event asserts a row landed, so a refusal
        must leave the stream untouched."""
        with pytest.raises(memory.UnknownScope):
            self._memo(conn, tmp_path, scope="galaxy")
        assert read_events(events_path(tmp_path)) == []

    def test_unknown_scope_is_refused(self, conn, tmp_path):
        with pytest.raises(memory.UnknownScope):
            self._memo(conn, tmp_path, scope="galaxy")

    def test_unknown_kind_is_refused(self, conn, tmp_path):
        with pytest.raises(memory.UnknownMemoKind):
            self._memo(conn, tmp_path, kind="opinion")

    @pytest.mark.parametrize("field", ("key", "body", "evidence", "obtained_by"))
    def test_empty_required_field_is_refused(self, conn, tmp_path, field):
        with pytest.raises(memory.EmptyMemoField):
            self._memo(conn, tmp_path, **{field: "   "})

    def test_control_the_well_formed_memo_above_is_what_empty_fields_are_compared_against(
        self, conn, tmp_path
    ):
        # Negative control for the four cases above: the same call, unmodified,
        # must succeed — otherwise "refused" would be the only outcome this
        # class could ever observe.
        assert self._memo(conn, tmp_path).startswith("m_")

    def test_a_duplicate_scope_and_key_is_refused(self, conn, tmp_path):
        self._memo(conn, tmp_path)
        with pytest.raises(memory.DuplicateMemoKey):
            self._memo(conn, tmp_path)


# --- observe: absence, presence, and the contradiction event ---------------


class TestObserve:
    def test_a_failing_probe_records_absence_as_a_fact(self, conn, tmp_path, monkeypatch):
        monkeypatch.setattr(safety, "agent_env", lambda base=None: _absent_env())
        pid = memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)
        result = memory.observe(
            conn, events_path(tmp_path), RUN_ID, (pid, "run", "docker", PROBE_CMD),
            tmp_path, "/bin/sh", now=NOW,
        )
        assert result["value"] is None
        assert result["exit_code"] != 0
        row = conn.execute(
            "SELECT value, exit_code FROM observation WHERE probe_id = ?", (pid,)
        ).fetchone()
        assert row == (None, result["exit_code"])

    def test_a_passing_probe_records_its_value(self, conn, tmp_path, monkeypatch):
        bindir = _bindir(tmp_path, PROBE_BIN)
        monkeypatch.setattr(safety, "agent_env", lambda base=None: _present_env(bindir))
        pid = memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)
        result = memory.observe(
            conn, events_path(tmp_path), RUN_ID, (pid, "run", "docker", PROBE_CMD),
            tmp_path, "/bin/sh", now=NOW,
        )
        assert result["value"] == str(bindir / PROBE_BIN)
        assert result["exit_code"] == 0

    def test_the_first_ever_observation_emits_no_contradiction(self, conn, tmp_path, monkeypatch):
        monkeypatch.setattr(safety, "agent_env", lambda base=None: _absent_env())
        pid = memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)
        memory.observe(
            conn, events_path(tmp_path), RUN_ID, (pid, "run", "docker", PROBE_CMD),
            tmp_path, "/bin/sh", now=NOW,
        )
        types = [e["type"] for e in read_events(events_path(tmp_path))]
        assert "memory.contradicted" not in types

    def test_an_unchanged_value_across_runs_emits_nothing(self, two_runs, tmp_path, monkeypatch):
        """Negative control for the contradiction event (the note's §6 proof #4)."""
        conn = two_runs
        monkeypatch.setattr(safety, "agent_env", lambda base=None: _absent_env())
        pid = memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)
        memory.observe(
            conn, events_path(tmp_path), RUN_ID, (pid, "run", "docker", PROBE_CMD),
            tmp_path, "/bin/sh", now=NOW,
        )
        memory.observe(
            conn, events_path(tmp_path), OTHER_RUN_ID, (pid, "run", "docker", PROBE_CMD),
            tmp_path, "/bin/sh", now=LATER,
        )
        types = [e["type"] for e in read_events(events_path(tmp_path))]
        assert "memory.contradicted" not in types

    def test_a_changed_value_across_runs_fires_with_was_and_now(
        self, two_runs, tmp_path, monkeypatch
    ):
        conn = two_runs
        bindir = _bindir(tmp_path, PROBE_BIN)
        pid = memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)

        monkeypatch.setattr(safety, "agent_env", lambda base=None: _absent_env())
        memory.observe(
            conn, events_path(tmp_path), RUN_ID, (pid, "run", "docker", PROBE_CMD),
            tmp_path, "/bin/sh", now=NOW,
        )
        monkeypatch.setattr(safety, "agent_env", lambda base=None: _present_env(bindir))
        memory.observe(
            conn, events_path(tmp_path), OTHER_RUN_ID, (pid, "run", "docker", PROBE_CMD),
            tmp_path, "/bin/sh", now=LATER,
        )

        events = [
            e for e in read_events(events_path(tmp_path)) if e["type"] == "memory.contradicted"
        ]
        assert len(events) == 1
        assert events[0]["data"]["probe"] == "docker"
        assert events[0]["data"]["was"] is None
        assert events[0]["data"]["now"] == str(bindir / PROBE_BIN)


# --- render_index_body: read-time -------------------------------------------


class TestIndex:
    def test_an_unregistered_store_says_so(self, conn):
        body = memory.render_index_body(conn, RUN_ID)
        assert "No memos recorded." in body
        assert "No probes registered." in body

    def test_a_probe_never_observed_renders_unobserved_with_its_command(self, conn):
        memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)
        body = memory.render_index_body(conn, RUN_ID)
        assert f"docker: UNOBSERVED — run: `{PROBE_CMD}`" in body

    def test_a_prior_runs_observation_never_renders_as_this_runs_fact(
        self, two_runs, tmp_path, monkeypatch
    ):
        """The note's §6 proof #3, stated directly: index built with run 1's
        observation and no run 2 observation shows UNOBSERVED, never the old
        value."""
        conn = two_runs
        bindir = _bindir(tmp_path, PROBE_BIN)
        monkeypatch.setattr(safety, "agent_env", lambda base=None: _present_env(bindir))
        pid = memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)
        memory.observe(
            conn, events_path(tmp_path), RUN_ID, (pid, "run", "docker", PROBE_CMD),
            tmp_path, "/bin/sh", now=NOW,
        )
        # Run 1's index shows the fact.
        assert f"docker: {bindir / PROBE_BIN}" in memory.render_index_body(conn, RUN_ID)
        # Run 2 has not observed anything yet: UNOBSERVED, never run 1's value.
        body2 = memory.render_index_body(conn, OTHER_RUN_ID)
        assert "docker: UNOBSERVED" in body2
        assert str(bindir / PROBE_BIN) not in body2

    def test_most_specific_scope_wins_for_a_repeated_key(self, conn, tmp_path):
        memory.record_memo(
            conn, events_path(tmp_path), RUN_ID, scope="global", kind="convention",
            key="style", body="global style", evidence="e", obtained_by="o", recorded_at=NOW,
        )
        memory.record_memo(
            conn, events_path(tmp_path), RUN_ID, scope="run", kind="convention",
            key="style", body="run-specific style", evidence="e", obtained_by="o", recorded_at=NOW,
        )
        body = memory.render_index_body(conn, RUN_ID)
        assert "run-specific style" in body
        assert "global style" not in body

    def test_a_run_scoped_memo_from_a_different_run_does_not_apply_here(self, two_runs, tmp_path):
        conn = two_runs
        memory.record_memo(
            conn, events_path(tmp_path), RUN_ID, scope="run", kind="convention",
            key="style", body="run 1's style", evidence="e", obtained_by="o", recorded_at=NOW,
        )
        body = memory.render_index_body(conn, OTHER_RUN_ID)
        assert "run 1's style" not in body
        assert "No memos recorded." in body

    def test_control_a_global_memo_does_cross_into_the_next_run(self, two_runs, tmp_path):
        """Negative control for the case above: scope is what is filtered, not
        "any memo from an earlier run"."""
        conn = two_runs
        memory.record_memo(
            conn, events_path(tmp_path), RUN_ID, scope="global", kind="convention",
            key="style", body="the global style", evidence="e", obtained_by="o", recorded_at=NOW,
        )
        body = memory.render_index_body(conn, OTHER_RUN_ID)
        assert "the global style" in body


# --- the Docker replay: the note's §6 proof #1, end to end ------------------


class TestDockerReplay:
    def test_absent_at_t0_present_at_t1_the_next_runs_index_says_present(
        self, two_runs, tmp_path, monkeypatch
    ):
        conn = two_runs
        pid = memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)

        # t0: docker is absent.
        monkeypatch.setattr(safety, "agent_env", lambda base=None: _absent_env())
        memory.observe(
            conn, events_path(tmp_path), RUN_ID, (pid, "run", "docker", PROBE_CMD),
            tmp_path, "/bin/sh", now=NOW,
        )
        run1_body = memory.render_index_body(conn, RUN_ID)
        assert "docker: ABSENT" in run1_body

        # The binary appears.
        bindir = _bindir(tmp_path, PROBE_BIN)
        monkeypatch.setattr(safety, "agent_env", lambda base=None: _present_env(bindir))
        memory.observe(
            conn, events_path(tmp_path), OTHER_RUN_ID, (pid, "run", "docker", PROBE_CMD),
            tmp_path, "/bin/sh", now=LATER,
        )

        run2_body = memory.render_index_body(conn, OTHER_RUN_ID)
        assert f"docker: {bindir / PROBE_BIN}" in run2_body
        # Negative control, verbatim from the design note's §6: the string
        # ABSENT must not appear for that probe in run 2's index.
        for line in run2_body.splitlines():
            if line.strip().startswith("- docker:"):
                assert "ABSENT" not in line


# --- re-probe helpers (unit level; wiring is tested from the real callers) --


class TestRecheckAbsent:
    def test_a_present_capability_is_removed_from_the_missing_set(
        self, conn, tmp_path, monkeypatch
    ):
        bindir = _bindir(tmp_path, PROBE_BIN)
        monkeypatch.setattr(safety, "agent_env", lambda base=None: _present_env(bindir))
        memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)
        still = memory.recheck_absent(
            conn, events_path(tmp_path), RUN_ID, tmp_path, "/bin/sh", ("docker",), now=NOW
        )
        assert still == ()

    def test_control_a_still_absent_capability_stays_missing(self, conn, tmp_path, monkeypatch):
        monkeypatch.setattr(safety, "agent_env", lambda base=None: _absent_env())
        memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)
        still = memory.recheck_absent(
            conn, events_path(tmp_path), RUN_ID, tmp_path, "/bin/sh", ("docker",), now=NOW
        )
        assert still == ("docker",)

    def test_a_name_with_no_registered_probe_is_left_as_found(self, conn, tmp_path):
        still = memory.recheck_absent(
            conn, events_path(tmp_path), RUN_ID, tmp_path, "/bin/sh", ("no-such-probe",), now=NOW
        )
        assert still == ("no-such-probe",)


class TestProbesContradictingAbsence:
    def test_a_probe_named_in_the_text_and_present_now_is_returned(
        self, conn, tmp_path, monkeypatch
    ):
        bindir = _bindir(tmp_path, PROBE_BIN)
        monkeypatch.setattr(safety, "agent_env", lambda base=None: _present_env(bindir))
        memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)
        found = memory.probes_contradicting_absence(
            conn, events_path(tmp_path), RUN_ID, tmp_path, "/bin/sh",
            "docker is unavailable in this environment", now=NOW,
        )
        assert found == ("docker",)

    def test_control_text_naming_no_known_probe_returns_nothing(self, conn, tmp_path, monkeypatch):
        bindir = _bindir(tmp_path, PROBE_BIN)
        monkeypatch.setattr(safety, "agent_env", lambda base=None: _present_env(bindir))
        memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)
        found = memory.probes_contradicting_absence(
            conn, events_path(tmp_path), RUN_ID, tmp_path, "/bin/sh",
            "the network endpoint is unreachable", now=NOW,
        )
        assert found == ()

    def test_control_a_named_probe_still_absent_is_not_returned(self, conn, tmp_path, monkeypatch):
        monkeypatch.setattr(safety, "agent_env", lambda base=None: _absent_env())
        memory.register_probe(conn, scope="run", name="docker", command=PROBE_CMD)
        found = memory.probes_contradicting_absence(
            conn, events_path(tmp_path), RUN_ID, tmp_path, "/bin/sh",
            "docker is unavailable in this environment", now=NOW,
        )
        assert found == ()


# --- write_memory_index: the §2 stamp discipline ----------------------------


class TestWriteMemoryIndex:
    def test_regenerates_a_stamped_file(self, conn, tmp_path):
        path = memory.write_memory_index(conn, RUN_ID, root=tmp_path, generated_at=GENERATED_AT)
        text = path.read_text(encoding="utf-8")
        assert parse_stamp(text) is not None
        assert "# Memory" in text

    def test_refuses_a_human_authored_file(self, conn, tmp_path):
        (tmp_path / memory.MEMORY_FILENAME).write_text("# my own notes\n", encoding="utf-8")
        with pytest.raises(RefusingHumanOverwrite):
            memory.write_memory_index(conn, RUN_ID, root=tmp_path, generated_at=GENERATED_AT)

    def test_control_a_previously_stamped_file_is_freely_regenerated(self, conn, tmp_path):
        memory.write_memory_index(conn, RUN_ID, root=tmp_path, generated_at=GENERATED_AT)
        # No raise: a file this function wrote itself is always regenerable.
        memory.write_memory_index(conn, RUN_ID, root=tmp_path, generated_at=GENERATED_AT)


# --- reaching the delegate path: the payload's one rendered text -----------


def _fake_claude(tmp_path: Path) -> tuple[Path, Path]:
    log = tmp_path / "calls.jsonl"
    report = {
        "result": "done",
        "session_id": "sid-1",
        "num_turns": 1,
        "usage": {},
    }
    body = (
        f"#!{sys.executable}\n"
        "import json, sys\n"
        f"open({str(log)!r}, 'a').write(sys.stdin.read() + chr(0))\n"
        f"print(json.dumps({report!r}))\n"
    )
    script = tmp_path / "fake-claude"
    script.write_text(body, encoding="utf-8")
    script.chmod(0o755)
    return script, log


def test_the_memory_index_reaches_the_delegate_executors_stdin(tmp_path):
    """PARALLEL-BUILD.md rule 2: the index-building function passing its own
    unit test proves nothing about whether the delegate path ever sees it.
    `DelegateExecutor.run_step` sends `payload.render()` on stdin
    (`plimsoll/executor.py`); this drives that real code path with a fake
    `claude` binary and reads the index back out of what was actually sent.
    """
    script, log = _fake_claude(tmp_path)
    pinned = PinnedContext(
        goal="build the thing",
        item_id="i_aaaaaaaaaaaa",
        statement="do it",
        state="running",
        verify_commands=("test -f out.txt",),
        blocked=(),
        memory_index=f"- docker: ABSENT   (probe: `{PROBE_CMD}`, exit 1)",
    )
    payload = assemble_payload("EXECUTE", pinned, carry="note")
    executor = DelegateExecutor(claude_bin=str(script))

    result = executor.run_step("i_aaaaaaaaaaaa", tmp_path, payload)

    assert result.text == "done"
    sent = log.read_text(encoding="utf-8").split("\x00")[0]
    assert "## Memory" in sent
    assert "docker: ABSENT" in sent
    assert sent == payload.render()
