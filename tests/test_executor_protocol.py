"""1b-1: the Executor seam (SPEC.md §16) changes nothing about the 1a path.

Three assertions, one claim: ``LoopExecutor`` is ``loop.run_step`` behind a
protocol, not a reimplementation of it.

- ``LoopExecutor`` satisfies the ``Executor`` protocol at runtime.
- A single step through ``LoopExecutor`` equals the same step through
  ``loop.run_step`` directly — same script, same ``StepResult``.
- The 1a end-to-end closed run driven through an explicit ``LoopExecutor``
  is identical to the default path. "Byte-identical" here means: every
  deterministic artifact compares equal as bytes (out1.txt, out2.txt,
  SPEC.md, ASSUMPTIONS.md, checklist.yaml — the driver pins run id, clock
  and script), and the event stream compares equal after dropping the
  fields no fixed clock and no fixed machine can pin: each event's ``ts``,
  ``commit.made``'s ``sha`` (commit ids hash the commit timestamp), and
  ``run.started``'s probed capacity readings (added 2026-08-02: two runs
  seconds apart read different available memory on a busy box).
  Everything else — seq, type, item ids, receipt ids, tree SHAs, verify
  exits — must match exactly.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from plimsoll import e2e_closed, loop
from plimsoll.events import events_path
from plimsoll.executor import Executor, LoopExecutor
from plimsoll.faux_backend import FauxBackend, text_response, tool_call_response
from plimsoll.loop import PinnedContext, assemble_payload

ITEM = "i_aaaaaaaaaaaa"


def _pinned() -> PinnedContext:
    return PinnedContext(
        goal="build the thing",
        item_id=ITEM,
        statement="do it",
        state="running",
        verify_commands=("test -f out.txt",),
        blocked=(),
    )


def _script() -> list:
    """EXECUTE-shaped: one write, then the closing note."""
    return [
        tool_call_response([("write_file", {"path": "out.txt", "content": "built\n"})]),
        text_response("wrote out.txt"),
    ]


# --- the protocol -----------------------------------------------------------


def test_loop_executor_satisfies_protocol():
    executor = LoopExecutor(backend=FauxBackend(script=[]), model="faux-1")
    assert isinstance(executor, Executor)


def test_a_bare_object_does_not():
    assert not isinstance(object(), Executor)


# --- one step, both ways ----------------------------------------------------


def test_loop_executor_equals_run_step(tmp_path):
    """Same payload, same script — the seam adds nothing and loses nothing."""
    payload = assemble_payload("EXECUTE", _pinned(), carry="note from PREPARE")

    direct_root = tmp_path / "direct"
    direct_root.mkdir()
    direct = loop.run_step(
        payload, FauxBackend(script=_script()), direct_root, model="faux-1"
    )

    seam_root = tmp_path / "seam"
    seam_root.mkdir()
    executor = LoopExecutor(backend=FauxBackend(script=_script()), model="faux-1")
    seamed = executor.run_step(ITEM, seam_root, payload)

    assert seamed == direct  # StepResult is a frozen dataclass — full equality
    assert (seam_root / "out.txt").read_bytes() == (
        direct_root / "out.txt"
    ).read_bytes()


# --- the whole 1a e2e closed run, both ways ---------------------------------


def _stable_events(project: Path) -> list[dict]:
    """The event stream minus the fields no two runs can share.

    Three now, not two. `run.started` carries the machine as probed at run
    start (`capacity`, added 2026-08-02), and `memory_available_mb` is a live
    reading: two runs seconds apart on a busy box read different numbers, so
    the comparison this test exists to make started failing whenever the two
    readings happened to differ. It passed alone and failed under the full
    suite, which is what a machine-dependent value in a cross-run equality
    check looks like from the outside.

    The volatile readings are dropped and the rest of the block is kept, so
    the constants the narrowing applies are still compared: those are the
    same on both paths and a difference in them would be a real one.
    """
    events = []
    for line in events_path(project).read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        event.pop("ts")
        if event["type"] == "commit.made":
            event["data"].pop("sha")
        if event["type"] == "run.started" and "capacity" in event["data"]:
            for probed in ("memory_available_mb", "cpus"):
                event["data"]["capacity"].pop(probed, None)
        events.append(event)
    return events


def test_stable_events_drops_the_probed_readings_and_keeps_the_constants(tmp_path):
    """Control for the normalisation above: it must strip exactly the volatile half.

    Written against the real defect rather than a contrived one. Two streams
    identical apart from the machine's available memory must compare equal,
    because that difference is the box and not the code; two differing in
    `worker_memory_mb`, which is a constant both paths apply, must not, because
    that difference would be real. Against the pre-fix helper the first
    assertion fails, which is the whole of what went wrong.
    """

    def stream(project: Path, memory_mb: int, cpus: float, worker_mb: int) -> Path:
        events_path(project).parent.mkdir(parents=True, exist_ok=True)
        events_path(project).write_text(
            json.dumps(
                {
                    "run_id": "r_000000000000",
                    "seq": 0,
                    "ts": "2026-08-02T00:00:00.000Z",
                    "type": "run.started",
                    "item_id": None,
                    "data": {
                        "mode": "closed",
                        "capacity": {
                            "memory_available_mb": memory_mb,
                            "cpus": cpus,
                            "worker_memory_mb": worker_mb,
                            "worker_memory_measured": False,
                        },
                    },
                }
            )
            + "\n",
            encoding="utf-8",
        )
        return project

    busy = stream(tmp_path / "busy", 3200, 2.0, 1024)
    idle = stream(tmp_path / "idle", 7523, 4.0, 1024)
    retuned = stream(tmp_path / "retuned", 7523, 4.0, 2048)

    assert _stable_events(busy) == _stable_events(idle)
    assert _stable_events(idle) != _stable_events(retuned)


def _git_shape(project: Path) -> tuple[str, str]:
    """Commit subjects and signature states — content, not timestamped ids."""
    out = subprocess.run(
        ["git", "-C", str(project), "log", "--reverse", "--format=%s|%G?"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    files = subprocess.run(
        ["git", "-C", str(project), "ls-files"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return out, files


def test_e2e_closed_identical_through_loop_executor(tmp_path):
    """The 1a e2e closed run, default path vs explicit LoopExecutor."""
    default_project = tmp_path / "default"
    default_project.mkdir()
    e2e_closed._run(default_project)

    seamed_project = tmp_path / "seamed"
    seamed_project.mkdir()
    e2e_closed._run(
        seamed_project,
        make_executor=lambda backend: LoopExecutor(backend=backend, model="faux-1"),
    )

    # _run already asserted every 1a clause on both paths; now the artifacts.
    for name in ("out1.txt", "out2.txt", "SPEC.md", "ASSUMPTIONS.md", "checklist.yaml"):
        assert (seamed_project / name).read_bytes() == (
            default_project / name
        ).read_bytes(), f"{name} differs through the seam"

    assert _stable_events(seamed_project) == _stable_events(default_project)
    assert _git_shape(seamed_project) == _git_shape(default_project)
