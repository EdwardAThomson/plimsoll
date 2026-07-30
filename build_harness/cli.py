"""`harness run` — the front door: one prompt in, a built project out.

Everything before this assembled runs programmatically (the e2e drivers) or
drove a run that already existed (`build_harness.detached`, which needs a
``--run-id`` and a frozen checklist). This is the piece that turns a prompt
into that run: git init, SURVEY, INTERPRET, PLAN, freeze, first commit, then
hand off to the loop.

`--model` is plumbed to whichever executor is selected. On the delegate path
it reaches `claude -p --model`, which takes an alias (`opus`, `sonnet`,
`haiku`, `fable`) or a full id; on the loop path it is the API model id
(`claude-opus-5`, `claude-sonnet-4-6`, …). Before this the delegate silently
inherited whatever the CLI was configured to, so a run's model was neither
chosen nor recorded.
"""

from __future__ import annotations

import argparse
import os
import secrets
import sqlite3
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from build_harness import detached, loop, safety
from build_harness import environment as env_probe
from build_harness.db import open_db
from build_harness.events import events_path
from build_harness.executor import DelegateExecutor
from build_harness.interpret import interpret
from build_harness.lifecycle import run_loop
from build_harness.plan import plan
from build_harness.presets import Preset
from build_harness.survey import survey

DEFAULT_DELEGATE_MODEL = "opus"
DEFAULT_LOOP_MODEL = "claude-opus-5"


class CliError(Exception):
    """Anything that should exit non-zero with a message, not a traceback."""


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=root,
        env=safety.agent_env(),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise CliError(f"git {' '.join(args)}: {proc.stderr.strip()}")
    return proc.stdout


def _ensure_repo(root: Path) -> None:
    """A run commits per item, so the target must be a repo before item 1."""
    if (root / ".git").exists():
        return
    _git(root, "init", "-q")
    # §9: agent commits are unsigned and carry a distinct identity. Set at
    # repo scope so the operator's global signing config is untouched.
    _git(root, "config", "commit.gpgsign", "false")


def _commit_preamble(root: Path, run_id: str) -> None:
    """Spec, assumptions and checklist land as the run's first commit.

    So a misread prompt is visible in the first minute rather than at the end
    (SPEC.md §1). Local only: the harness ships no remote-write path at all
    (SPEC.md §8), and test_safety scans this file to keep it that way.
    """
    _git(root, "add", "-A")
    if not _git(root, "status", "--porcelain").strip():
        return
    # Same identity the per-item commits use (loop.HARNESS_AUTHOR_*): the
    # preamble commit is the harness's, not the operator's.
    _git(
        root,
        "-c",
        f"user.name={loop.HARNESS_AUTHOR_NAME}",
        "-c",
        f"user.email={loop.HARNESS_AUTHOR_EMAIL}",
        "commit",
        "-q",
        "-m",
        f"{run_id}: spec, assumptions and frozen checklist",
    )


# `backend` and `executor` answer different questions (SCHEMA.md §1): what
# carried the bytes, and which side owned the tool loop. Both keys here are
# llm-backends' own ids (`llm_interface.initialize_llm` accepts exactly
# 'codex', 'api', 'gemini-cli', 'claude-cli'), so §1's "llm-backends id"
# stays literally true on the delegate path — the harness parses the CLI's
# JSON itself rather than through `claude_cli_interface`, which drops the
# usage this project exists to record, but the transport is the same one.
_BACKEND_ID = {"loop": "api", "delegate": "claude-cli"}


def _insert_run_row(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    prompt: str,
    executor_kind: str,
    model: str,
    preset: str,
    now: int,
) -> None:
    """The run row at run start, `backend` and `executor` kept distinct.

    Both once received the same value: the executor kind went into
    `backend`'s placeholder and `executor` was never named at all, so it took
    its `'loop'` default. Every delegate run therefore recorded the wrong
    transport and claimed the harness had owned the loop — and because
    `lifecycle._emit_run_started_once` reads the executor off this row, the
    `run.started` event said so too.
    """
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
            " model, preset, executor, started_at) VALUES (?, ?, 'closed', '',"
            " 'create', ?, ?, ?, ?, ?)",
            (
                run_id,
                prompt,
                _BACKEND_ID[executor_kind],
                model,
                preset,
                executor_kind,
                now,
            ),
        )


def cmd_run(args: argparse.Namespace) -> int:
    root = Path(args.directory).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)

    executor_kind = args.executor or detached.select_executor(os.environ)
    model = args.model or (
        DEFAULT_DELEGATE_MODEL if executor_kind == "delegate" else DEFAULT_LOOP_MODEL
    )
    run_id = args.run_id or f"r_{secrets.token_hex(6)}"
    now = int(time.time())
    generated_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    if executor_kind == "delegate":
        from build_harness.delegate_backend import DelegateBackend

        # INTERPRET and PLAN validate a tool call, so they need a Backend even
        # on the delegate path — §16 assumed str -> str was enough and it was
        # not. This backend exists for exactly those two calls.
        backend = DelegateBackend(model=model, cwd=root)
        executor = DelegateExecutor(model=model)
    else:
        from build_harness.live_backend import LiveBackend

        backend = LiveBackend(model=model)
        executor = None  # run_item builds the default LoopExecutor

    _ensure_repo(root)
    print(f"run {run_id}  executor={executor_kind}  model={model}\n  {root}", flush=True)

    conn = open_db(root)
    try:
        inventory = survey(root)
        # Probed fresh every run and handed to both preamble calls: the first
        # real run planned eleven `python -m pytest` verifies on a box with no
        # `python`, and every item was unbuildable the moment it froze (§6).
        env_block = env_probe.render()
        print(
            f"survey: {len(inventory)} document(s); "
            f"interpreter {env_probe.python_interpreter()}",
            flush=True,
        )

        _insert_run_row(
            conn,
            run_id=run_id,
            prompt=args.prompt,
            executor_kind=executor_kind,
            model=model,
            preset=args.preset,
            now=now,
        )

        interp = interpret(
            args.prompt,
            inventory,
            backend,
            run_id=run_id,
            root=root,
            generated_at=generated_at,
            model=model,
            preset=Preset.from_name(args.preset) if hasattr(Preset, "from_name") else None,
            environment=env_block,
        )
        with conn:
            conn.execute(
                "UPDATE run SET mode = ?, goal = ?, disposition = ? WHERE id = ?",
                (interp.mode, interp.goal, interp.decision, run_id),
            )
        print(f"interpret: {interp.decision}, {interp.mode}", flush=True)

        plan(
            args.prompt,
            interp,
            backend,
            conn,
            run_id=run_id,
            root=root,
            generated_at=generated_at,
            created_at=now,
            environment=env_block,
        )
        count = conn.execute(
            "SELECT count(*) FROM item WHERE run_id = ?", (run_id,)
        ).fetchone()[0]
        print(f"plan: {count} item(s), frozen", flush=True)

        _commit_preamble(root, run_id)
        print("Read SPEC.md and ASSUMPTIONS.md now — a misread prompt is the one", flush=True)
        print("failure the rest of the machinery cannot catch.\n", flush=True)

        if args.detach:
            conn.close()
            pid = detached.start(
                root,
                run_id=run_id,
                backend="live" if executor_kind == "loop" else "faux",
                model=model,
                executor=executor_kind,
            )
            print(f"detached, pid {pid}. Follow with: harness progress {root}")
            return 0

        status = run_loop(
            conn,
            events_path(root),
            run_id,
            None if executor_kind == "delegate" else backend,
            root,
            now=now,
            model=model,
            control_root=root,
            executor=executor,
            clock=lambda: int(time.time()),
        )
        print(f"\nrun ended: {status}")
        return 0 if status == "goal_verified" else 1
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001 - already closed on the detach path
            pass


def cmd_progress(args: argparse.Namespace) -> int:
    """The operator's window on a detached run (SPEC.md §7).

    A thin delegation to `progress.main`, which owns §7's fail-loudly rule: a
    monitor that cannot reach the state it watches reports FAIL rather than
    printing nothing, because "nothing happened" and "I cannot see" must not
    look alike. This wrapper previously called a `progress.render` that does
    not exist and passed a `run_id` the renderer has no parameter for, so
    every invocation raised — the operator's only view of a detached run,
    broken in the one command that has no test.
    """
    from build_harness import progress

    root = Path(args.directory).expanduser().resolve()
    return progress.main([str(root)])


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="harness")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="build a project from one prompt")
    run.add_argument("directory", help="target directory (created if absent)")
    run.add_argument("--prompt", required=True, help="what to build")
    run.add_argument(
        "--model",
        default=None,
        help="delegate: a claude CLI alias (opus, sonnet, haiku, fable) or full"
        f" id. loop: an API model id. Default: {DEFAULT_DELEGATE_MODEL!r} on the"
        f" delegate, {DEFAULT_LOOP_MODEL!r} on the loop.",
    )
    run.add_argument("--executor", choices=("loop", "delegate"), default=None)
    run.add_argument("--preset", default="full", help="autonomy preset (SPEC.md §1)")
    run.add_argument("--run-id", default=None)
    run.add_argument(
        "--detach",
        action="store_true",
        help="return immediately; the run survives this terminal (SPEC.md §7)",
    )
    run.set_defaults(func=cmd_run)

    prog = sub.add_parser("progress", help="what a run has done")
    prog.add_argument("directory")
    # No --run-id: `render_progress` reports the latest run in the database and
    # takes no run selector, so the flag advertised a capability that did not
    # exist. It never worked — the command raised before reaching it.
    prog.set_defaults(func=cmd_progress)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except CliError as exc:
        print(f"harness: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nharness: interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
