"""`plimsoll run` — the front door: one prompt in, a built project out.

Everything before this assembled runs programmatically (the e2e drivers) or
drove a run that already existed (`plimsoll.detached`, which needs a
``--run-id`` and a frozen checklist). This is the piece that turns a prompt
into that run: git init, SURVEY, INTERPRET, PLAN, freeze, first commit, then
hand off to the loop.

`--model` is plumbed to whichever executor is selected. On the delegate path
it reaches `claude -p --model`, which takes an alias (`opus`, `sonnet`,
`haiku`, `fable`) or a full id; on the loop path it is the API model id
(`claude-opus-5`, `claude-sonnet-4-6`, …). Before this the delegate silently
inherited whatever the CLI was configured to, so a run's model was neither
chosen nor recorded.

`plimsoll finding` is here for the same reason `pause`/`stop`/`resume` are:
`findings.record_finding` existed, with a table, a renderer and a stall check
built on top of it, and nothing outside the e2e driver could call it. An open
run's whole currency is findings (SPEC.md §7), so with no way in, `progress`
reported "established: nothing yet" at a run that had established plenty and
`stall` (whose definition of a result is a `finding.recorded` event) called
every open run permanently stalled. A subcommand rather than a tool
definition because the delegate executor owns its own tool loop: a shell
command is the one channel both executors can reach.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from plimsoll import (
    amend,
    bounds,
    detached,
    lifecycle,
    loop,
    memory,
    presets,
    queue,
    repo,
    routes,
    safety,
    tiering,
    watcher,
)
from plimsoll import environment as env_probe
from plimsoll import interpret as interpret_acceptance
from plimsoll import turn as turn_module
from plimsoll import verify as verify_shell
from plimsoll.db import open_db
from plimsoll.events import events_path
from plimsoll.findings import FINDINGS_FILENAME, FindingError, record_finding
from plimsoll.interpret import RefusingHumanOverwrite, interpret
from plimsoll.lifecycle import run_loop
from plimsoll.plan import (
    MAX_PLAN_ATTEMPTS,
    ChecklistRefused,
    PlanError,
    plan_until_accepted,
)
from plimsoll.survey import survey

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
    """A run commits per item, so the target must be a repo before item 1.

    The exclude runs on **both** paths, the adopted repository included, and it
    runs before `_commit_preamble`. That ordering is the whole of why it is
    here as well as in `loop.run_item`: the preamble's own ``git add -A`` is the
    run's first commit, and on an ``adopt`` run against a target the operator
    has been running tests in, the ``__pycache__`` is already sitting there
    before item 1 exists. It writes into ``.git/info/exclude``, never into the
    operator's ``.gitignore``, which is the same rule the `commit.gpgsign` line
    below follows: configure our own side, edit nothing of theirs.
    """
    if (root / ".git").exists():
        repo.ensure_artifact_excludes(root)
        return
    _git(root, "init", "-q")
    # §9: agent commits are unsigned and carry a distinct identity. Set at
    # repo scope so the operator's global signing config is untouched.
    _git(root, "config", "commit.gpgsign", "false")
    repo.ensure_artifact_excludes(root)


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
    #
    # `--no-gpg-sign` for the same reason `loop.commit_item` passes it: SPEC.md
    # §9 says agent commits are unsigned, and signing is not ours to do with
    # the operator's key. `_ensure_repo` sets `commit.gpgsign=false`, but only
    # on a repo it creates — it returns early when `.git` already exists, which
    # is every `adopt` run. Run r_8c3fa83af970 died here: a clone inherited a
    # global `commit.gpgsign=true` with `gpg.format=ssh`, git asked for the key
    # passphrase, and the preamble commit failed *after* PLAN had frozen an
    # eleven-item checklist. The flag is per-command on purpose; setting config
    # on an adopted repo would edit the operator's repository to suit us.
    _git(
        root,
        "-c",
        f"user.name={loop.HARNESS_AUTHOR_NAME}",
        "-c",
        f"user.email={loop.HARNESS_AUTHOR_EMAIL}",
        "commit",
        "-q",
        "--no-gpg-sign",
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
#
# Kept as the meaning of ``--executor``, which names two of the four routes.
# `routes.ROUTES` is the authority now, and everything that used to read this
# dict reads a `routes.Route` instead: the mapping only ever answered "which
# backend id" and three other questions had to be asked elsewhere (does this
# route return real tool calls, does it charge in dollars, what model by
# default), which is how a fourth route would have arrived with a dollar
# ceiling it cannot measure.
_BACKEND_ID = {"loop": "api", "delegate": "claude-cli"}


def _route_from_args(
    route_id: str | None, executor_kind: str | None
) -> routes.Route:
    """The route this run takes, from ``--route``, ``--executor``, or the env.

    ``--executor`` predates routes and still means what it meant: ``loop`` is
    Anthropic's API, ``delegate`` is ``claude -p``. Naming both is allowed only
    where they agree: a run launched as ``--route codex-cli --executor loop``
    has asked for two incompatible things, and picking one of them silently is
    how a run comes to record a configuration nobody chose.
    """
    if route_id is not None and executor_kind is not None:
        route = routes.ROUTES[route_id]
        if route.executor_kind != executor_kind:
            raise CliError(
                f"--route {route_id!r} owns its tool loop as {route.executor_kind!r},"
                f" and --executor {executor_kind!r} says otherwise. Drop one:"
                " --route is the finer of the two and --executor names only"
                " 'api' (loop) and 'claude-cli' (delegate)"
            )
        return route
    if route_id is not None:
        return routes.ROUTES[route_id]
    if executor_kind is not None:
        return routes.route_for_executor_kind(executor_kind)
    return routes.select(os.environ)


def _ceiling_from_args(
    unit: str | None, value: float | None, backend: str
) -> tuple[str | None, float | None]:
    """The run ceiling (SPEC.md §5), supplied whole by the operator or not at all.

    Three refusals, all before any state is written, and none of them a
    default. Half a ceiling is not a ceiling, so a unit without a value (or the
    reverse) is refused rather than completed with a guess — this run's
    recorded assumption is that the operator supplies both explicitly, because
    anything the harness picks is a ceiling nobody chose. A non-positive value
    is refused because every value divides into every observation. And the unit
    must be what this backend charges in: ``bounds.check_ceiling_unit`` is the
    authority and its message names both units, so the operator sees what they
    asked for and what the run would actually have measured.
    """
    if unit is None and value is None:
        # No ceiling. Not a ceiling of infinity, and not $50 either: §5's
        # defaults are what D2/D3 record as the wrong unit on this project's
        # backends, and inventing one here is the "control that silently does
        # not exist" §5 warns about, wearing the other face.
        return None, None
    if unit is None or value is None:
        raise CliError(
            "--ceiling-unit and --ceiling-value are supplied together or not at"
            f" all (got unit={unit!r}, value={value!r}): SPEC.md §5's ceiling"
            " has no default, so there is nothing to complete the other half"
            " with"
        )
    if value <= 0:
        raise CliError(
            f"--ceiling-value must be positive; got {value!r}. Every run is"
            " already past a ceiling of zero, and an alert at every multiple of"
            " it is not a signal"
        )
    try:
        bounds.check_ceiling_unit(unit, backend)
    except bounds.CeilingUnitMismatch as exc:
        raise CliError(str(exc)) from exc
    return unit, value


def _insert_run_row(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    prompt: str,
    executor_kind: str,
    model: str,
    preset: str,
    now: int,
    ceiling_unit: str | None = None,
    ceiling_value: float | None = None,
    verify_shell: str | None = None,
    on_foreign_commit: str = bounds.DEFAULT_FOREIGN_COMMIT_POLICY,
    backend_id: str | None = None,
    model_tiers: str | None = None,
    max_parallel: int = 1,
    max_repairs: int = bounds.DEFAULT_MAX_REPAIRS,
) -> None:
    """The run row at run start, `backend` and `executor` kept distinct.

    Both once received the same value: the executor kind went into
    `backend`'s placeholder and `executor` was never named at all, so it took
    its `'loop'` default. Every delegate run therefore recorded the wrong
    transport and claimed the harness had owned the loop — and because
    `lifecycle._emit_run_started_once` reads the executor off this row, the
    `run.started` event said so too.

    The two ceiling columns default to NULL here rather than to §5's figures,
    which is the whole of "no default": a run whose operator named neither flag
    has no ceiling, and `lifecycle.check_run_ceiling` has nothing to check.

    `verify_shell` (schema v20) is the one place the run's shell is decided.
    Every later reader takes it from this row through `verify.shell_for_run`:
    PLAN, to state it in its prompt and to parse the frozen commands with
    `<shell> -n`; `verify.run_verify`, to execute them. NULL here reads back as
    `/bin/sh`, which is what a run with no recorded shell has always used.

    `on_foreign_commit` (schema v25) joins them for the reason `cmd_resume`
    gives for every one of them: a setting the run does not record is a setting
    nobody can identify afterwards, so two runs stop being comparable and a
    resumed run silently changes regime. `--max-parallel` is what that costs
    when it is left on argv only (`tests/test_resume_parallel.py`).

    `model_tiers` (schema v26) is the fifth of that family and the newest
    reason for it: once the steps of one item may run on different models, the
    only thing that makes two runs' bills comparable is knowing which policy
    each ran under. NULL means no tiering, which is what every run before v26
    had. `backend_id` is the route's own id, passed rather than derived,
    because there are now four routes and only two executor kinds.

    `max_parallel` (schema v29) is the sixth, and the one the family's other
    comments cite as the worked example of not recording a setting: it rode on
    argv only, so `cmd_resume` had nothing to restore and a run started
    parallel came back serial. Recorded here, it is `resume`'s default; alone
    in the family it may still be overridden there, because it is an operator
    budget rather than part of what the run's numbers mean.

    `max_repairs` (schema v32) is the seventh: how many repair steps one
    attempt may take after a failed verify before the failure is recorded and
    the tree reset (`plimsoll/repair.py`). Recorded because it changes what a
    run's attempt counts and costs mean, and written explicitly even at the
    default, because NULL is reserved for a run that predates the column and
    reads back as none (`bounds.LEGACY_MAX_REPAIRS`).
    """
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend,"
            " model, preset, executor, started_at, ceiling_unit, ceiling_value,"
            " verify_shell, on_foreign_commit, model_tiers, max_parallel,"
            " max_repairs)"
            " VALUES (?, ?, 'closed', '', 'create', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
            " ?)",
            (
                run_id,
                prompt,
                backend_id or _BACKEND_ID[executor_kind],
                model,
                preset,
                executor_kind,
                now,
                ceiling_unit,
                ceiling_value,
                verify_shell,
                on_foreign_commit,
                model_tiers,
                max_parallel,
                max_repairs,
            ),
        )


def _watch(
    root: Path, run_id: str, loop_pid: int, *, notify_cmd: str | None = None
) -> int | None:
    """Put a watcher on a run nobody is sitting in front of (SPEC.md §7).

    Every detached hand-off goes through here, because "detached is not
    supervised" is a sentence §7 writes as a warning and this codebase had
    turned into a fact: `plimsoll/watcher.py` has alerted on FAIL, STALL,
    BLOCKED, ENDED, SILENT and UNREADABLE since #17, with tests, and nothing
    has ever started it. Run r_8d33e3b4185c halted twenty-one minutes after
    launch on 2026-08-02 and the operator read about it nine and a half hours
    later; the machinery to page them existed the whole time and was reachable
    from nowhere (LATER.md, "The failure mode of this codebase is unreachable
    machinery").

    The watcher is scoped to this run, told which pid to outlive by one scan,
    and cannot fail the hand-off: `start_watcher` reports and returns None
    rather than raising, so a run whose supervisor will not start is a run
    that proceeds unsupervised, exactly as every run before this did.
    """
    watcher_pid = detached.start_watcher(
        root, run_id, notify_cmd=notify_cmd, until_pid=loop_pid
    )
    if watcher_pid is not None:
        print(
            f"watching, pid {watcher_pid}. Alerts append to"
            f" {watcher.alerts_path(root)}"
            + (" and go to --notify-cmd" if notify_cmd else "")
        )
    return watcher_pid


def _report_unverified(conn, run_id: str) -> None:
    """Say which acceptance criteria left the run unverified, at the terminal.

    The run row and the stream both carry this, and neither is in front of the
    operator when the command returns. A status word alone is the shape this
    project keeps repairing: an instrument that reports a failure without
    reporting what failed sends the reader to guess. Read back from the
    `run.ended` event rather than recomputed, so what is printed is what was
    recorded.
    """
    row = conn.execute(
        "SELECT data FROM event WHERE run_id = ? AND type = 'run.ended'"
        " ORDER BY seq DESC LIMIT 1",
        (run_id,),
    ).fetchone()
    acceptance = (json.loads(row[0]).get("acceptance") or {}) if row else {}
    vacuous = acceptance.get("vacuous") or ()
    if not acceptance.get("criteria"):
        if vacuous:
            # Recorded, executed, and every one of them discounted. Saying
            # "none were recorded" here would be false and would send the
            # reader to INTERPRET for a defect that is in the criteria's
            # content rather than their absence.
            print(
                f"  all {len(vacuous)} acceptance criteria passed at freeze,"
                " before any item ran, so none of them attests to anything this"
                " run built and none is counted. Nothing verified the goal."
            )
            for entry in vacuous:
                print(f"  passed at freeze: {entry['criterion']}")
                _print_criterion_id(entry)
            return
        print(
            "  no acceptance criteria were recorded for this run, so nothing"
            " verified the goal."
        )
        return
    print(
        f"  {acceptance['passed']} of {acceptance['criteria']} acceptance"
        " criteria passed."
    )
    for entry in acceptance.get("failed", ()):
        print(f"  failed (exit {entry['exit_code']}): {entry['criterion']}")
        print(f"    {entry['command']}")
        _print_criterion_id(entry)
    for entry in acceptance.get("unrunnable", ()):
        # Never called failed: it did not run, and saying otherwise points the
        # operator at their own work for a defect in ours.
        print(f"  could not run: {entry['criterion']}")
        print(f"    {entry['command']}")
        print(f"    {entry['complaint']}")
        _print_criterion_id(entry)
    if vacuous:
        # Why the denominator above is smaller than the number of criteria the
        # run froze. Named, because "which ones" is the next question and the
        # id is what `amend-acceptance` takes from a reader who thinks one of
        # them was worth keeping.
        print(
            f"  {len(vacuous)} further criteria passed at freeze, before any"
            " item ran, so they attest to nothing this run built and are not"
            " counted above."
        )
        for entry in vacuous:
            print(f"    {entry['criterion']}")
            _print_criterion_id(entry)
    elif acceptance.get("passed_at_freeze"):
        # The freeze baseline's one output on the dispositions that discount
        # nothing. Against a tree that already held work, passing at freeze is
        # ordinary and these were counted; it is still worth a reader knowing
        # which part of the verdict was true before the run started.
        print(
            f"  {len(acceptance['passed_at_freeze'])} criteria also passed at"
            " freeze, against the tree this run was pointed at rather than what"
            " it built."
        )


def _print_criterion_id(entry: dict) -> None:
    """Name the criterion, so a wrong one can be corrected without grepping.

    Absent from every run frozen before schema v24, which had no ids to print.
    """
    if entry.get("criterion_id"):
        print(
            f"    {entry['criterion_id']} : if this criterion is itself wrong:"
            " plimsoll amend-acceptance"
        )


def cmd_run(args: argparse.Namespace) -> int:
    route = _route_from_args(getattr(args, "route", None), args.executor)
    executor_kind = route.executor_kind
    model = args.model or route.default_model
    # Refused here, with nothing created, for the reason the ceiling check
    # below is: the operator retypes one flag instead of cleaning up after a
    # run that should never have started. A step that decides what counts as
    # proof is not tierable at any price (`tiering.UNTIERABLE_CALLS`).
    try:
        step_models = tiering.parse_step_model_args(getattr(args, "step_model", None))
    except tiering.UntierableCall as exc:
        raise CliError(str(exc)) from exc
    plan = tiering.ModelPlan(base=model, steps=step_models)
    # Ahead of the directory, the repo and the database: a ceiling this backend
    # cannot measure is refused with nothing created. The route knows what it
    # charges in, so the check needs no database read.
    ceiling_unit, ceiling_value = _ceiling_from_args(
        args.ceiling_unit, args.ceiling_value, route.id
    )
    if args.notify_cmd is not None and not args.detach:
        # Refused here rather than ignored there. An attached run has an
        # operator watching it by definition, so there is no watcher to hand
        # this to; accepting the flag anyway would leave someone believing
        # they had arranged to be paged. This whole fix exists because a
        # notification path that quietly did not run cost nine and a half
        # hours (r_8d33e3b4185c), and a flag that quietly does nothing is the
        # same mistake with the operator's own hand on it.
        raise CliError(
            "--notify-cmd needs --detach: it configures the watcher started"
            " alongside a detached run, and an attached run has you in front"
            " of it instead"
        )

    root = Path(args.directory).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)

    run_id = args.run_id or f"r_{secrets.token_hex(6)}"
    now = int(time.time())
    generated_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    # INTERPRET, PLAN and growth validate a tool call, so every route needs a
    # Backend. §16 assumed str -> str was enough on the delegate path and it
    # was not (LATER.md). `routes.build_backend` is the one constructor; the
    # executor is `None` on a loop route, where `run_item` builds the default
    # LoopExecutor over the backend.
    backend = routes.build_backend(route, model=model, root=root)
    executor = routes.build_executor(
        route, model=model, step_models=plan.as_mapping(), backend=backend
    )
    if executor is None and plan.as_mapping():
        # The tier has to reach the transport, not merely the record. On a
        # loop route that means rebinding the backend per step, which a
        # backend declares by carrying `with_model`; a backend that does not
        # would run every step on its own model while the event stream said
        # otherwise. Checked here, before the run row, for the same reason the
        # ceiling unit is.
        for step, tier in plan.as_mapping().items():
            try:
                turn_module.backend_for_model(backend, tier)
            except turn_module.ModelTierUnsupported as exc:
                raise CliError(
                    f"--step-model {step}={tier} cannot be honoured on route"
                    f" {route.id!r}: {exc}"
                ) from exc

    _ensure_repo(root)
    tier_note = (
        "  tiers=" + ",".join(f"{k}:{v}" for k, v in sorted(plan.as_mapping().items()))
        if plan.as_mapping()
        else ""
    )
    print(
        f"run {run_id}  route={route.id}  executor={executor_kind}"
        f"  model={model}{tier_note}\n  {root}",
        flush=True,
    )
    if not safety.sandbox_available():
        # Disclosed at start rather than discovered in a transcript: the
        # shell door degrades to a plain shell on a kernel that withholds
        # unprivileged user namespaces, and the operator deciding whether to
        # walk away is the one who needs to know.
        print(
            "sandbox: unavailable on this kernel; agent shell and verify"
            " commands run unsandboxed",
            flush=True,
        )

    conn = open_db(root)
    # Before SURVEY, because the window this closes opens here. Everything
    # from this line to `detached.start` runs in the foreground, which on a
    # delegate run is minutes: r_bf597934b31e spent eight of them between
    # launch and detach. With no pid recorded, `progress` found nothing behind
    # the run and printed "NO LOOP … It was interrupted rather than finished"
    # at a run that was mid-INTERPRET and fine. The pid is what turns that into
    # the true statement, and the `finally` below is what stops it becoming the
    # opposite lie once this process is gone.
    detached.record_pid(root)
    try:
        inventory = survey(root)
        # Probed fresh every run and handed to both preamble calls: the first
        # real run planned eleven `python -m pytest` verifies on a box with no
        # `python`, and every item was unbuildable the moment it froze (§6).
        env_block = env_probe.render()
        # Resolved here and nowhere else in the package. It goes onto the run
        # row below, PLAN reads it back to write for it and to parse the frozen
        # commands with `<shell> -n`, and `verify.run_verify` reads it back to
        # execute them. One probe, one record, many readers: a second probe is
        # a second answer, and run r_d8fd827fa511 is what a checklist written
        # for one shell and executed by another costs.
        shell = verify_shell.resolve_shell()
        print(
            f"survey: {len(inventory)} document(s); "
            f"interpreter {env_probe.python_interpreter()}",
            flush=True,
        )
        # Disclosed rather than assumed. PLAN is told this same string, and an
        # operator reading the preamble can see which dialect the run's frozen
        # verifies were written for before a single item runs.
        print(f"verify shell: {shell}", flush=True)

        _insert_run_row(
            conn,
            run_id=run_id,
            prompt=args.prompt,
            executor_kind=executor_kind,
            model=model,
            preset=args.preset,
            now=now,
            ceiling_unit=ceiling_unit,
            ceiling_value=ceiling_value,
            verify_shell=shell,
            on_foreign_commit=args.on_foreign_commit,
            backend_id=route.id,
            model_tiers=plan.to_json(),
            max_parallel=args.max_parallel,
            max_repairs=args.max_repairs,
        )

        interp = interpret(
            args.prompt,
            inventory,
            backend,
            conn,
            run_id=run_id,
            root=root,
            generated_at=generated_at,
            recorded_at=now,
            model=model,
            # `presets.resolve`, not a hasattr probe for a constructor that has
            # never existed: `Preset.from_name` is absent, so this read `None`
            # on every real run and INTERPRET's `auto_decide` gate was never
            # applied. A `--preset dry` run recorded assumptions the operator
            # had explicitly withheld the authority to record. Resolving here
            # also means an unknown name raises `UnknownPreset` at the one
            # place SPEC.md §1 says it must be loud.
            preset=presets.resolve(args.preset),
            environment=env_block,
        )
        with conn:
            conn.execute(
                "UPDATE run SET mode = ?, goal = ?, disposition = ? WHERE id = ?",
                (interp.mode, interp.goal, interp.decision, run_id),
            )
        print(f"interpret: {interp.decision}, {interp.mode}", flush=True)

        try:
            # `model=model`, like INTERPRET above it and the loop below it.
            # Omitted here, `plan_until_accepted` and `plan` took their
            # `model: str = "faux-1"` default and PLAN's `Turn` recorded
            # `faux-1` on every live run. The call still reached the right
            # model — the backend was constructed with it and prices the
            # reply, so `PlanResult.usage` (model and cost alike) was always
            # truthful — which is exactly why this survived: the wrong value
            # went into a field nothing in `plan()` reads back, and would have
            # become visible only once something did. That is the shape
            # LATER.md calls unreachable machinery, wearing its other face: a
            # fact recorded wrongly where no consumer has yet arrived.
            plan_until_accepted(
                args.prompt,
                interp,
                backend,
                conn,
                run_id=run_id,
                root=root,
                generated_at=generated_at,
                created_at=now,
                model=model,
                environment=env_block,
            )
        except ChecklistRefused as exc:
            # The end of the road for this run, and it has to read like one.
            # Handled here rather than at the `main` boundary alone because
            # only this frame knows the two things the operator needs: that
            # PLAN was asked again and refused again, and that the refusal
            # came before any work, so re-running the same command costs
            # nothing but the preamble. `main` still catches PlanError as the
            # backstop under this, for the other five types and for any call
            # site that does not think to.
            raise CliError(
                f"PLAN was refused at freeze on all {MAX_PLAN_ATTEMPTS}"
                " attempts and the run did not start. No checklist was frozen,"
                " no item rows were written and no work was done, so nothing"
                " needs undoing: re-run the same command, or sharpen the"
                " prompt first. The last refusal, in full:\n\n"
                f"{exc}"
            ) from exc
        count = conn.execute(
            "SELECT count(*) FROM item WHERE run_id = ?", (run_id,)
        ).fetchone()[0]
        print(f"plan: {count} item(s), frozen", flush=True)

        # The criteria, executed once before any item does work. A criterion
        # that already passes here has asserted nothing about what this run is
        # about to build, which is SPEC.md §3 rule 3's negative control asked
        # of the run's own goal instead of an item's verify. Recorded, never a
        # refusal: on an adopt or extend run against an existing tree, passing
        # at freeze is the ordinary case.
        #
        # Here rather than inside PLAN or the loop because this is the one
        # place that is after the criteria exist and before anything has been
        # built, and it is on the near side of `--detach` so an attached run
        # and a detached one both get it.
        baseline = interpret_acceptance.freeze_baseline(
            conn, events_path(root), run_id, root, now=now
        )
        already = [r for r in baseline.results if r.passed]
        print(
            f"acceptance baseline: {len(already)} of {len(baseline.results)}"
            " criteria already pass before any item has run",
            flush=True,
        )
        if already and lifecycle.discounts_vacuous(conn, run_id):
            # Only where the tree was empty a moment ago and a passing criterion
            # is therefore suspect on its face. Saying it on an adopt run would
            # be crying wolf at the ordinary case, which is how a signal stops
            # being read.
            #
            # It says what will happen rather than what to think about it
            # (2026-08-05): on such a run these criteria are discounted at the
            # ending (`lifecycle.discount_vacuous`), so an operator who wants
            # one of them counted has this moment, before any money is spent, to
            # correct it or sharpen the prompt.
            #
            # Asked of `discounts_vacuous` rather than of `interp.decision`
            # (2026-08-06), because those two stopped agreeing: a `create` run
            # against a tree that already holds code keeps its criteria, and a
            # line promising the operator otherwise is a false prediction about
            # a verdict half an hour away.
            print(
                "  on a `create` run a criterion true before the work started"
                " cannot be evidence that the work happened, so these will not"
                " count toward the verdict. Any that should: stop now and"
                " correct them.",
                flush=True,
            )
            for result in already:
                print(f"  already true: {result.criterion}", flush=True)

        # SPEC.md §6's mandatory first-step-of-every-run re-probe (operator
        # decision, notes/memory-design.md §9's resolution): every
        # environment.py fact becomes a `probe` row and this run's reading of
        # it becomes an `observation`, before anything is committed. Alongside
        # `_commit_preamble` rather than inside `interpret`/`plan` above,
        # because those two ask INTERPRET and PLAN what the environment says,
        # while this is the harness's own durable record of it — and it runs
        # under `shell`, the same recorded `run.verify_shell` PLAN was told
        # about, per the operator's resolution that probe commands share it.
        memory.observe_environment(conn, events_path(root), run_id, root, shell, now=now)
        memory.write_memory_index(conn, run_id, root=root, generated_at=generated_at)
        print(
            f"memory: environment probed and recorded; {memory.MEMORY_FILENAME} written",
            flush=True,
        )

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
                # The child builds its own transport, so it has to be told
                # which of the four; ``--backend live|faux`` above predates
                # routes and cannot say. The tier policy is deliberately *not*
                # passed: the child reads `run.model_tiers` off the row, so
                # there is one copy of it and a resumed run inherits it by
                # there being nothing else to inherit. That is the difference
                # between this and `--max-parallel`.
                route=route.id,
                max_parallel=args.max_parallel,
            )
            print(f"detached, pid {pid}. Follow with: plimsoll progress {root}")
            _watch(root, run_id, pid, notify_cmd=args.notify_cmd)
            return 0

        status = run_loop(
            conn,
            events_path(root),
            run_id,
            None if executor_kind == "delegate" else backend,
            root,
            now=now,
            model=model,
            max_parallel=args.max_parallel,
            control_root=root,
            executor=executor,
            clock=lambda: int(time.time()),
            # The backend an open run's frontier growth asks. It is the one
            # already built above for INTERPRET and PLAN, and it is passed
            # separately because the item argument beside it is deliberately
            # None on the delegate path: growth is a harness-side model call
            # of PLAN's shape, not an item step, so the delegate owning the
            # tool loop does not mean there is nobody to ask.
            planner=backend,
        )
        print(f"\nrun ended: {status}")
        if status == "goal_unverified":
            _report_unverified(conn, run_id)
        return 0 if status == "goal_verified" else 1
    finally:
        # Only if it is still *ours*. On the detach path `detached.start` has
        # replaced it with the child's pid and the child is the run; deleting
        # that would put the report straight back where it started. On every
        # other exit — an attached run finishing, a refused PLAN, a crash in
        # the preamble — this process was the only thing behind the run, and a
        # pid file that outlives it makes `progress` report DEAD at a run that
        # merely stopped. A SIGKILL leaves the record standing, which is the
        # one case where DEAD is exactly right.
        detached.clear_pid(root)
        try:
            conn.close()
        except Exception:  # noqa: BLE001 - already closed on the detach path
            pass


def _latest_open_run(conn: sqlite3.Connection) -> sqlite3.Row:
    """The newest run row, whether or not it has ended."""
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT * FROM run ORDER BY started_at DESC, id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        raise CliError("no run in this directory's state database")
    return row


def _require_state(root: Path) -> None:
    if not (root / ".plimsoll" / "state.db").exists():
        raise CliError(f"no state database at {root}/.plimsoll/state.db")


def cmd_control(args: argparse.Namespace) -> int:
    """`pause` and `stop`: write the verb the loop polls between steps.

    Both are requests, not kills. The loop consumes the file at its next
    control poll, which is between steps rather than mid-step, so a verb
    written here takes effect within one step and never interrupts a
    half-finished item (SPEC.md §7).
    """
    root = Path(args.directory).expanduser().resolve()
    _require_state(root)
    verb = args.command
    if verb == "pause":
        lifecycle.request_pause(root)
    else:
        lifecycle.request_stop(root)

    # A verb nothing will ever read is worth saying out loud. It is not an
    # error — the file is honoured whenever a loop next runs — but an
    # operator who types `pause` at a dead run has to know it did not do
    # what they think, or they will wait for a state change that cannot come.
    if not detached.loop_alive(root):
        print(
            f"{verb} recorded, but no loop is running here, so nothing will"
            " act on it yet.\n  It will be consumed the moment a run"
            f" resumes — clear it with: rm {root}/.plimsoll/control",
            file=sys.stderr,
        )
        return 0
    pid = detached.recorded_pid(root)
    tail = "finish the current item, commit it, and end the run" if verb == "stop" \
        else "abandon the in-flight step, release its claim, and exit"
    print(f"{verb} requested of pid {pid}. The loop will {tail}.")
    print(f"Watch it land with: plimsoll progress {root}")
    return 0


def _require_recorded_shell(run: sqlite3.Row) -> None:
    """Refuse a resume whose recorded verify shell is not on this machine.

    A run's checklist is frozen against one shell: PLAN was told which
    (`plan._render_prompt`), every command and control was parsed by it
    (`plan.validate_verify_syntax`), and `verify.run_verify` executes under it.
    A resume on a different machine, or the same machine after someone removed
    a package, can meet a recorded shell that is not there.

    Refused, not downgraded. Falling back to `/bin/sh` is the defect itself:
    commands validated under bash executed by dash is exactly run
    r_d8fd827fa511, where 7 of 20 verifies could not parse and three items with
    correct code were parked. Nor can the checklist be re-planned, because it is
    frozen, and there is no third option that keeps the frozen commands
    meaningful. So the run stops here, before any item claims a worker, with the
    two things the operator can act on: which binary is missing, and that
    installing it makes the run resumable exactly as it was.

    NULL passes: a row written before schema v20 recorded nothing, and
    `verify.shell_for_run` answers `/bin/sh` for it, which every pre-v20 run
    already used and which POSIX guarantees is there.
    """
    shell = run["verify_shell"] if "verify_shell" in run.keys() else None
    if not shell or os.access(shell, os.X_OK):
        return
    raise CliError(
        f"run {run['id']} froze its checklist against {shell}, which is not"
        " executable on this machine. Every verify command and negative control"
        " in that checklist was parsed by that binary at freeze and has to be"
        " run by it; resuming under a different shell would judge the work with"
        " a parser it was never written for, which is the failure this column"
        " exists to prevent (run r_d8fd827fa511: 7 of 20 verifies used bash"
        " syntax, /bin/sh was dash, and three items whose code was correct were"
        f" parked). Install {shell} and resume, or start a fresh run here, whose"
        " PLAN will be told the shell this machine actually has."
    )


def _recorded_foreign_policy(run) -> str:
    """The run row's `on_foreign_commit`, for reporting only.

    The loop does not go through here: it reads the column itself through
    `bounds.foreign_commit_policy`, which is the one authority. This is the
    same value shown to the operator at the moment they resume, and it tolerates
    a row from before v25 the same way, because a resume of an old run is
    exactly when that row shape turns up.
    """
    try:
        recorded = run["on_foreign_commit"]
    except (KeyError, IndexError):
        recorded = None
    return recorded or bounds.DEFAULT_FOREIGN_COMMIT_POLICY


def _recorded_field(run, name: str, default=None):
    """One run-row column, tolerant of a row that lacks it.

    Same shape and same reason as `_recorded_foreign_policy` above, generalised
    because there are now several of these. A row from a database predating the
    column, and a row a caller assembled to drive one function, must not turn
    the read into a crash: `cmd_resume`'s job is to restart a run, and a run
    that could otherwise be resumed must not become unresumable over a column
    its row predates. Most reads through here are reports; `max_parallel` is
    load-bearing, and its default of 1 is what every pre-v29 resume already
    did.
    """
    try:
        return run[name] or default
    except (KeyError, IndexError):
        return default


def _set_max_repairs(root: Path, run_id: str, value: int | None) -> int | None:
    """Write ``run.max_repairs``; return what the row held before.

    The raw column, NULL included, so `cmd_resume` can put back exactly what
    was there: a run that predates schema v32 holds NULL, and restoring it as
    0 would turn "never recorded" into "an operator said no".
    """
    conn = open_db(root)
    try:
        (previous,) = conn.execute(
            "SELECT max_repairs FROM run WHERE id = ?", (run_id,)
        ).fetchone()
        with conn:
            conn.execute(
                "UPDATE run SET max_repairs = ? WHERE id = ?", (value, run_id)
            )
        return previous
    finally:
        conn.close()


def cmd_resume(args: argparse.Namespace) -> int:
    """Restart a detached loop over an existing run's queue.

    Per-item resume needs no checkpoint beyond the queue (SPEC.md §7): the
    frozen checklist and the per-item commits are already on disk, so this
    re-spawns the child and `run_loop` hands out the next unclaimed item.
    Executor and model come off the run row rather than being re-specified,
    so a resumed run cannot silently change either and make its own numbers
    incomparable (SCHEMA.md §1). The verify shell comes off it for the same
    reason and a stronger one: the frozen commands were parsed by that binary
    at freeze, so they have to be executed by it. It is not re-resolved here,
    and the one case that leaves is the one checked below.

    `on_foreign_commit` (schema v25) is the fourth of that family and takes no
    flag here for the same reason. It is not handed to the child either: the
    child opens this database, `bounds.foreign_commit_policy` reads the row,
    and the setting is inherited by there being only one copy of it. Passing
    it on argv as well would create a second copy that can disagree with the
    first. `--max-parallel` (schema v29) was that failure's worked example,
    with the row's copy missing entirely: a run started parallel resumed
    serial unless the flag was re-typed. The row records it now and is the
    default below, but it keeps its flag, alone in the family, because it is
    an operator budget rather than part of what the run's numbers mean:
    resuming with fewer workers on a busier machine is legitimate, so an
    explicit flag wins over the row. It is printed below because an operator
    resuming a run is owed the regime it will run under, exactly as they are
    already told its executor and model.

    `--max-repairs` (schema v32) is the second flag of that kind, and unlike
    `--max-parallel` it is **written to the row** when given, not passed to
    the child: the loop reads `bounds.repair_limit` off the row for every
    item, so the row has to be the one copy. It is offered here because the
    alternative is worse. A run started before v32 recorded nothing and reads
    back as no repairs, which is right as a default (a resume must not change
    regime unasked) and would otherwise be permanent: the run most likely to
    want a repair step is the long one already under way. An explicit flag is
    the operator asking, and the regime is printed below either way. Every
    repair is also its own record in the event stream (`repair` on
    `item.state_changed`), so a run whose bound moved halfway can still be
    read attempt by attempt.
    """
    root = Path(args.directory).expanduser().resolve()
    _require_state(root)
    conn = open_db(root)
    try:
        run = _latest_open_run(conn)
        # The row's copy, read the way every other recorded setting is read
        # here. NULL, and a row from a database predating schema v32, read
        # back as none: that is how every such run has always run.
        max_repairs = _recorded_field(
            run, "max_repairs", bounds.LEGACY_MAX_REPAIRS
        )
    finally:
        conn.close()

    _require_recorded_shell(run)

    if run["ended_at"] is not None:
        raise CliError(
            f"run {run['id']} already ended ({run['end_reason']}); a finished"
            " run is not resumable"
        )
    if detached.loop_alive(root):
        raise CliError(
            f"run {run['id']} is already running as pid"
            f" {detached.recorded_pid(root)}; refusing a second loop"
        )

    # A pause the loop never got to consume would otherwise re-pause the run
    # the instant it starts. Resuming is an explicit override of a pending
    # verb, so say which one is being discarded rather than dropping it
    # silently — `stop` and `pause` mean different things to discard.
    pending = lifecycle.read_control(root)
    if pending is not None:
        lifecycle.clear_control(root)
        print(f"discarding pending '{pending}' request", flush=True)

    executor_kind = run["executor"]
    model = run["model"]
    # Not re-specified and not re-derived: the child reads `run.backend` and
    # `run.model_tiers` off this row. A resume that picked its route from the
    # environment would silently move a run between transports, which is the
    # same class of mistake `--model` and `--executor` are withheld here for.
    route_id = _recorded_field(run, "backend", "unknown")
    tiers = tiering.ModelPlan.from_json(
        model, _recorded_field(run, "model_tiers")
    ).as_mapping()
    # The row's copy is the default and an explicit flag the override. NULL,
    # and a row from a database predating schema v29, read back as 1: serial
    # is what every such resume already did.
    max_parallel = (
        args.max_parallel
        if args.max_parallel is not None
        else _recorded_field(run, "max_parallel", 1)
    )
    # `--max-repairs`, written last: after every refusal above, so a resume
    # that was never going to happen (an ended run, a live loop, a recorded
    # shell this machine lacks) has not moved the run's recorded regime on
    # its way to saying no. Before the child starts, because the child reads
    # the row for its first item. And put back if the start itself fails, for
    # the same reason: a setting changed by a command that did nothing is a
    # change nobody asked for and nobody was told about.
    asked = getattr(args, "max_repairs", None)
    previous = _set_max_repairs(root, run["id"], asked) if asked is not None else None
    try:
        pid = detached.start(
            root,
            run_id=run["id"],
            backend="live" if executor_kind == "loop" else "faux",
            model=model,
            executor=executor_kind,
            max_parallel=max_parallel,
        )
    except BaseException:
        if asked is not None:
            _set_max_repairs(root, run["id"], previous)
        raise
    if asked is not None:
        max_repairs = asked
    tier_note = (
        "  tiers=" + ",".join(f"{k}:{v}" for k, v in sorted(tiers.items()))
        if tiers
        else ""
    )
    print(
        f"resumed {run['id']}  route={route_id}  executor={executor_kind}"
        f"  model={model}{tier_note}"
        f"  max-parallel={max_parallel}"
        f"  max-repairs={max_repairs}"
        f"  on-foreign-commit={_recorded_foreign_policy(run)}\n"
        f"detached, pid {pid}. Follow with: plimsoll progress {root}"
    )
    # A resumed run is as unattended as a detached one, and it is the run
    # most likely to halt again: it is usually resumed *from* a halt.
    # --notify-cmd is offered here although --model and --executor are not,
    # because those two change what the run's numbers mean and this changes
    # only who hears about them.
    _watch(root, run["id"], pid, notify_cmd=args.notify_cmd)
    return 0


def cmd_finding(args: argparse.Namespace) -> int:
    """Record one finding against the latest run: the agent's way in.

    An open run's result is not a commit, it is a claim with a route to its
    evidence (SPEC.md §7, SCHEMA.md §1). `findings.record_finding` has always
    been able to store one, and three things downstream read what it stores:
    `FINDINGS.md`, `progress`'s open rendering, and `stall`, whose definition
    of "a result landed" is literally a `finding.recorded` event. None of them
    could ever see anything, because nothing but the e2e driver called the
    recorder. This is the missing edge, and it is a subcommand so that the
    delegate executor (which owns its own tool loop and gets no tool
    definitions from us) can reach it by shelling out, exactly as the loop
    executor can.

    Validation is deliberately not repeated here: `record_finding` already
    refuses an empty claim/evidence/obtained_by, a ruled-out finding with no
    obstruction, and an established one carrying one. Those refusals are
    caught and re-raised as `CliError`, so the agent reads the same sentence
    the library raises rather than a traceback or a second, drifting copy of
    the rules. What this function owns is everything `record_finding` cannot
    see: which run, and that a named item belongs to it. It no longer owns any
    restriction on the run's mode or lifecycle, because there is not one left:
    both were retired, and the comments below say by what.
    """
    root = Path(args.directory).expanduser().resolve()
    _require_state(root)
    conn = open_db(root)
    try:
        run = _latest_open_run(conn)
        # An ended run may record a finding too, and this is the second half of
        # the same refusal `amend-verify` dropped, retired for the same reason
        # and necessarily at the same time. The amendment gate is paid with an
        # established finding of the run whose verify is being replaced. A
        # verify proved wrong after its run ended is proved wrong with evidence
        # gathered after the end, so refusing the finding there would have left
        # the reopened door with nothing able to unlock it: the correction path
        # reachable in principle and not in fact, which is the exact failure
        # 5be7909 fixed one case of and this file's own comments call this
        # codebase's signature bug.
        #
        # Nothing about a run's completion claim moves. A finding is not a
        # receipt and never ticked anything; `amend.unpark` refuses an ended
        # run, so no item changes state either. What the record gains is the
        # ability to say why an item really blocked, and what it keeps is the
        # ability to tell the two apart: `recorded_at` is after `run.ended_at`,
        # `finding.recorded` lands after `run.ended` in the stream, and
        # `FINDINGS.md` marks the block as recorded after the run ended.
        #
        # A closed run may record a finding. It could not until 2026-08-01, and
        # the refusal's own reasoning is what retired it: "a closed run's
        # progress rendering never reads the finding table, so a finding
        # recorded here would be stored where nothing looks". Both halves of
        # that stopped being true. `findings.write_findings` regenerates
        # FINDINGS.md on every insert regardless of mode, so it was always
        # visible on disk; and `amend.amend_verify` now reads the finding table
        # to decide whether a verify may be replaced.
        #
        # That second one is why the refusal had to go rather than merely being
        # inaccurate. The amendment gate requires an established finding naming
        # the verify. With findings refused on closed runs, the correction path
        # was unreachable on precisely the kind of run the July 33-against-29
        # incident happened on: a closed run, blocked at the retry limit, with
        # the code correct and the test wrong. Run r_b2c588921361 hit it again
        # on 2026-08-01. Built, tested, and unreachable from the one place that
        # needed it is this codebase's signature failure, and this was it in
        # the machinery meant to fix an instance of it.
        #
        # What stays true is the doctrine: on a closed run a finding is not
        # progress. Receipts are what a checklist item earns, `progress` still
        # renders no findings section for a closed run, and a finding here
        # exists to justify an amendment, not to report work.
        if args.item is not None:
            owner = conn.execute(
                "SELECT run_id FROM item WHERE id = ?", (args.item,)
            ).fetchone()
            # The foreign key would catch a nonexistent id, but not one
            # belonging to a different run, and neither refusal would be
            # legible. Both are the same mistake: a finding filed against work
            # this run did not do.
            if owner is None or owner["run_id"] != run["id"]:
                raise CliError(
                    f"no item {args.item!r} in run {run['id']}; --item must name"
                    " an item this run planned"
                )
        if args.status == "ruled_out":
            # SPEC.md §6's re-probe-at-consequence rule, second site (operator
            # decision, notes/memory-design.md §9.7): before an environmental
            # obstruction is recorded as a dead end, re-probe every registered
            # capability the claim/evidence/obstruction names. This is the
            # exact write fractal's $77 was spent building around — an
            # absence believed after the world had already changed — caught
            # at the CLI boundary an agent actually reaches, not merely
            # flagged after the row exists.
            contradicted = memory.probes_contradicting_absence(
                conn,
                events_path(root),
                run["id"],
                root,
                verify_shell.shell_for_run(conn, run["id"]),
                f"{args.claim}\n{args.evidence}\n{args.obstruction or ''}",
                now=int(time.time()),
            )
            if contradicted:
                raise CliError(
                    f"refused: {', '.join(contradicted)} re-probed present just"
                    " now, so ruling this out on an environmental obstruction"
                    " would record exactly the belief SPEC.md §6 exists to keep"
                    " out of durable storage. Re-check before ruling out — the"
                    " capability this claim names is here now, even if it was"
                    " not when the obstruction was first hit"
                )
        try:
            fid = record_finding(
                conn,
                events_path(root),
                run["id"],
                status=args.status,
                claim=args.claim,
                evidence=args.evidence,
                obtained_by=args.obtained_by,
                obstruction=args.obstruction,
                supersedes=args.supersedes,
                item_id=args.item,
                root=root,
                # Clocked here, never inside findings (project convention:
                # timestamps are parameters). Same two forms `run` uses.
                generated_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                recorded_at=int(time.time()),
            )
        except (FindingError, RefusingHumanOverwrite) as exc:
            raise CliError(str(exc)) from exc
        run_id = run["id"]
    finally:
        conn.close()

    print(f"recorded {fid} ({args.status}) against run {run_id}")
    print(f"{root / FINDINGS_FILENAME} regenerated; see: plimsoll progress {root}")
    return 0


def cmd_memo(args: argparse.Namespace) -> int:
    """Record one durable memo against the latest run: `memory`'s way in.

    Mirrors `cmd_finding` for the reason `plimsoll finding` and
    `plimsoll amend-verify` are subcommands at all: the delegate executor owns
    its own tool loop and gets no tool definitions from us, so a shell command
    is the one channel both executors can reach. Operator decision
    (notes/memory-design.md §9.3/9.4): this is the *only* write surface for
    `memo` in this version — `step_tools.py` grows no write tool, so a
    harness-owned loop step cannot write a memo at all, the same asymmetry
    `finding` already has against the delegate path.

    Validation is `memory.record_memo`'s, not repeated here: it already
    refuses an unknown scope/kind and an empty key/body/evidence/obtained_by,
    and a duplicate `(scope, key)`. Those refusals are caught and re-raised as
    `CliError`, so the agent reads the same sentence the library raises.
    """
    root = Path(args.directory).expanduser().resolve()
    _require_state(root)
    conn = open_db(root)
    try:
        run = _latest_open_run(conn)
        if args.item is not None:
            owner = conn.execute(
                "SELECT run_id FROM item WHERE id = ?", (args.item,)
            ).fetchone()
            if owner is None or owner["run_id"] != run["id"]:
                raise CliError(
                    f"no item {args.item!r} in run {run['id']}; --item must name"
                    " an item this run planned"
                )
        try:
            mid = memory.record_memo(
                conn,
                events_path(root),
                run["id"],
                scope=args.scope,
                kind=args.kind,
                key=args.key,
                body=args.body,
                evidence=args.evidence,
                obtained_by=args.obtained_by,
                rejected=args.rejected,
                item_id=args.item,
                recorded_at=int(time.time()),
            )
            memory.write_memory_index(
                conn,
                run["id"],
                root=root,
                generated_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
        except (memory.MemoryError, RefusingHumanOverwrite) as exc:
            raise CliError(str(exc)) from exc
        run_id = run["id"]
    finally:
        conn.close()

    print(f"recorded {mid} ({args.scope}:{args.key}) against run {run_id}")
    print(f"{root / memory.MEMORY_FILENAME} regenerated; see: plimsoll progress {root}")
    return 0


def cmd_amend(args: argparse.Namespace) -> int:
    """Replace a verify the run has proved wrong, and unpark what it blocked.

    The counterpart to `plimsoll finding`, and reachable for the same reason:
    the delegate executor owns its own tool loop and gets no tool definitions
    from us, so a subcommand is the only channel both executors share. A
    correction path that exists in the library and nowhere else is this
    codebase's signature failure, and it has already cost two runs.

    Validation belongs to `amend.amend_verify`, which owns the evidential
    gate; its refusals are re-raised verbatim so the agent reads the sentence
    the library raises rather than a second, drifting copy. What this owns is
    which run, and saying afterwards what the amendment did and did not move.

    An ended run is no longer refused. It used to be, on the ground that a
    finished run's checklist is history rather than a place to write, and the
    ground was half right. The incident that motivated this whole correction
    path was a closed run whose verify was proved wrong *after* it ended, and
    after the end is exactly when the evidence usually exists: the run has
    stopped competing for the tree, and the failing command can be re-run
    honestly. Refusing there left the ledger with a false statement about why
    an item blocked, permanently, which is a worse record than a corrected one.

    What is not opened is the tally. `amend.unpark` refuses an ended run, so
    the item stays blocked and "9 of 11 complete, 1 blocked" still describes
    the moment the run stopped. The amendment lands beside that as a later
    correction, marked as one on the `verify.amended` event and by its position
    after `run.ended` in the stream, and this prints which of the two happened.
    """
    root = Path(args.directory).expanduser().resolve()
    _require_state(root)
    conn = open_db(root)
    try:
        run = _latest_open_run(conn)
        after_end = run["ended_at"] is not None
        end_reason = run["end_reason"]
        try:
            new_id = amend.amend_verify(
                conn,
                events_path(root),
                run["id"],
                root=root,
                verify_cmd_id=args.verify,
                command=args.command,
                justified_by=args.justified_by,
                negative_control=args.negative_control,
                now=int(time.time()),
            )
        except amend.AmendError as exc:
            raise CliError(str(exc)) from exc
        item_id = conn.execute(
            "SELECT item_id FROM verify_cmd WHERE id = ?", (new_id,)
        ).fetchone()[0]
        moved = amend.unpark(
            conn, events_path(root), run["id"], item_id, now=int(time.time())
        )
        run_id = run["id"]
    finally:
        conn.close()

    print(f"amended {args.verify} -> {new_id} on {item_id} (run {run_id})")
    print(f"justified by {args.justified_by}; the superseded verify is kept")
    if after_end:
        print(
            f"run {run_id} had already ended ({end_reason}): this is a"
            f" correction to the run's record, not a change to what it did."
            f" {item_id} stays blocked and the run's own tally is untouched"
        )
    elif moved:
        print(f"{item_id} returned to ready; resume with: plimsoll resume {root}")
    else:
        print(f"{item_id} was not parked; nothing to unblock")
    return 0


def cmd_amend_acceptance(args: argparse.Namespace) -> int:
    """Replace an acceptance criterion the run has proved wrong.

    `amend-verify` one level up, and a subcommand for the same reason: the
    delegate executor owns its own tool loop, so a shell command is the one
    channel both executors reach.

    The gate is `amend.amend_acceptance`'s and its refusals are re-raised
    verbatim. What this owns is which run, what happens afterwards, and saying
    which of the two happened, because that differs by whether the run is
    still going, and it is the part an operator most needs to be told without
    having to know the rule.

    The ended case is the ordinary one, and by construction rather than by
    policy: the criteria execute once, at the point the run would otherwise
    end, so the earliest moment anyone can know one is wrong is after that.
    The gate requires the criterion to have failed at the ending, which is why
    the branch below is short. A run whose criteria executed and which is
    nonetheless still open is a run that died between `run_acceptance` and
    `end_run`; it has stated no verdict yet, so there is nothing to recheck
    and nothing to say beyond what was amended.

    On an **ended** run the verdict does not move. The criteria are executed
    again (`recheck_acceptance`) and the answer is recorded beside the run's
    own ending rather than in it, marked as later by `after_run_ended`, by its
    position after `run.ended` in the stream, and by being a different event
    type entirely. A run that silently became `goal_verified` afterwards would
    be a worse record than one that stayed wrong: nothing would then separate
    a goal that was met from a check that was rewritten until it passed.

    The recheck runs every criterion, not only the amended one. A verdict
    assembled from one fresh answer and fifteen remembered ones is not a
    verdict about any single moment, which is the defect this whole file keeps
    repairing in other places.
    """
    root = Path(args.directory).expanduser().resolve()
    _require_state(root)
    conn = open_db(root)
    try:
        run = _latest_open_run(conn)
        run_id = run["id"]
        after_end = run["ended_at"] is not None
        end_reason = run["end_reason"]
        try:
            new_id = amend.amend_acceptance(
                conn,
                events_path(root),
                run_id,
                root=root,
                criterion_id=args.criterion,
                command=args.command,
                justified_by=args.justified_by,
                negative_control=args.negative_control,
                now=int(time.time()),
            )
        except amend.AmendError as exc:
            raise CliError(str(exc)) from exc
        print(f"amended {args.criterion} -> {new_id} (run {run_id})")
        print(f"justified by {args.justified_by}; the superseded criterion is kept")
        if not after_end:
            print(
                f"run {run_id} has not closed, so it has claimed no verdict to"
                " recheck; the corrected criterion is what any later ending"
                " will execute"
            )
            return 0
        verdict = interpret_acceptance.recheck_acceptance(
            conn, events_path(root), run_id, root, now=int(time.time())
        )
        would_be = lifecycle.goal_verdict(run["mode"], verdict)
        summary = verdict.summary()
    finally:
        conn.close()

    print(
        f"run {run_id} had already ended ({end_reason}): the run row keeps that"
        " verdict, because it is true about the moment the run stopped"
    )
    print(
        f"rechecked on the corrected criteria: {summary['passed']} of"
        f" {summary['criteria']} passed, which would be {would_be}"
    )
    for entry in summary.get("failed", ()):
        print(f"  still failing (exit {entry['exit_code']}): {entry['criterion']}")
    for entry in summary.get("unrunnable", ()):
        print(f"  still cannot run: {entry['criterion']}")
    return 0 if would_be == "goal_verified" else 1


def cmd_unblock(args: argparse.Namespace) -> int:
    """Release a parked item, on the operator's authority and their reason.

    `queue.unblock` has always existed and its docstring has always called it
    "an operator action", and until now no operator could reach it. The only
    path to it was `amend-verify`, which unparks as a side effect of replacing
    a verify — so an item parked behind a verify that turned out to be *fine*
    could only be released by pretending its test needed changing. That is the
    correction path being used to launder a decision it was not built for.

    Deliberately not evidence-gated, unlike `amend-verify`. Replacing a test
    changes what the run will accept forever after, so it has to be paid for
    with a finding. Releasing an item changes only whether it is tried again,
    and the verify still stands: an item released here that fails again is
    re-parked by the breaker. What is required instead is a reason, recorded
    on the `blocked.cleared` event, because an override nobody has to justify
    is one nobody will remember making.

    `--reset-failures` is separate and off by default. `queue.unblock` never
    touches the counter (SPEC.md §3's breaker: cleared by success only, never
    by promotion, or an item cycles block-recover-exhaust forever). Zeroing it
    is right only when the failures were against something that has since been
    established as wrong or fixed, and saying so explicitly keeps that a
    decision rather than a default.
    """
    root = Path(args.directory).expanduser().resolve()
    _require_state(root)
    if not args.reason.strip():
        raise CliError("--reason must say why; an unrecorded override is a gap")
    conn = open_db(root)
    try:
        run = _latest_open_run(conn)
        if run["ended_at"] is not None:
            raise CliError(
                f"run {run['id']} already ended ({run['end_reason']}); a finished"
                " run's queue is history"
            )
        owner = conn.execute(
            "SELECT run_id, state, consecutive_failures FROM item WHERE id = ?",
            (args.item,),
        ).fetchone()
        if owner is None or owner["run_id"] != run["id"]:
            raise CliError(
                f"no item {args.item!r} in run {run['id']}; --item must name an"
                " item this run planned"
            )
        if owner["state"] != "blocked":
            raise CliError(
                f"item {args.item} is {owner['state']!r}, not blocked; there is"
                " nothing to release"
            )
        failures = owner["consecutive_failures"]
        if args.reset_failures:
            with conn:
                conn.execute(
                    "UPDATE item SET consecutive_failures = 0 WHERE id = ?",
                    (args.item,),
                )
        try:
            queue.unblock(
                conn, events_path(root), args.item, reason=f"operator: {args.reason}"
            )
        except queue.QueueError as exc:
            raise CliError(str(exc)) from exc
        run_id = run["id"]
    finally:
        conn.close()

    print(f"released {args.item} in run {run_id}: {args.reason}")
    if args.reset_failures:
        print(f"consecutive_failures reset from {failures} to 0")
    else:
        print(
            f"consecutive_failures left at {failures}; the breaker re-parks it"
            " on the next failure"
        )
    print(f"resume with: plimsoll resume {root}")
    return 0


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
    from plimsoll import progress

    root = Path(args.directory).expanduser().resolve()
    return progress.main([str(root)] + (["--full"] if args.full else []))


def _non_negative_int(text: str) -> int:
    """``--max-repairs``'s type: a whole number, zero allowed, nothing below it.

    Refused at the parser rather than by the column's CHECK, so the operator
    gets a usage error naming the flag and not an ``IntegrityError`` from a
    database they did not know they were writing to.
    """
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a whole number, got {text!r}") from None
    if value < 0:
        raise argparse.ArgumentTypeError(f"must be 0 or more, got {value}")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="plimsoll")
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
    run.add_argument(
        "--route",
        choices=tuple(routes.ROUTES),
        default=None,
        help="which transport carries the bytes and who is billed. "
        + "; ".join(f"{r.id}: {r.description}" for r in routes.ROUTES.values())
        + ". Default: the first route whose credential is in the environment,"
        " else claude-cli. Finer than --executor, which names only 'api'"
        " (loop) and 'claude-cli' (delegate); naming both is allowed only"
        " where they agree.",
    )
    run.add_argument(
        "--step-model",
        action="append",
        default=None,
        metavar="STEP=MODEL",
        help="run one step of every item on a different model, e.g."
        " --step-model COMMIT=claude-haiku-4-5. Repeatable. Only"
        f" {' and '.join(tiering.TIERABLE_STEPS)} are offered, and the refusal"
        " for everything else is the point rather than an omission: INTERPRET,"
        " PLAN and growth author the spec, the checklist, every verify and"
        " every negative control, and EXECUTE writes what gets committed. A"
        " cheaper model deciding what counts as proof does not buy a cheaper"
        " answer, it buys a cheaper lie. PREPARE writes a note that nothing"
        " commits and the verify catches, and COMMIT summarises an"
        " already-staged diff with no tools at all, after the receipt gate has"
        " passed. The policy is recorded on the run row and each step's actual"
        " model in a step.model event, so two runs stay comparable.",
    )
    run.add_argument(
        "--max-parallel",
        type=int,
        default=1,
        help="how many independent items may run at once (default 1). PLAN"
        " marks items parallel; this is the operator's ceiling on how many of"
        " them are actually in flight, because each one is a whole session"
        " being billed at the same time. It is not the only bound: the machine"
        " is re-read at every dispatch and narrows the batch further when"
        " there is not memory for it, saying so on stderr when it does.",
    )
    run.add_argument(
        "--max-repairs",
        type=_non_negative_int,
        default=bounds.DEFAULT_MAX_REPAIRS,
        help="how many repair steps one attempt of an item may take after its"
        f" verify fails (default {bounds.DEFAULT_MAX_REPAIRS}). When an item's"
        " work finished and a verify command then failed, the model is handed"
        " that failure and the tree it built, once, and the whole verify"
        " sequence is run again; only if that still fails is the attempt"
        " recorded as failed and the tree reset for a retry. 0 turns it off:"
        " every failed verify resets, as before schema v32. Not taken after a"
        " step that was stopped or crashed, a verify that hung or exited 2, or"
        " inside a parallel build batch's landing. Recorded on the run row.",
    )
    # Named for the event, not for a temperament. `--foreign-commits strict`
    # was the obvious pair and `strict`/`lenient` invite exactly the reading
    # this setting has to avoid, that the loose end of it means "ignore it".
    # It does not: both values detect, both record, and the difference is
    # whether the item is failed over it or attributed correctly and allowed
    # to stand. `refuse` and `record` say which of those happens, in the words
    # `loop._land_phase` uses for them, so `--help` and the code agree.
    #
    # Not offered on `resume`. It is read off the run row there, with
    # `executor`, `model` and `verify_shell`, for the reason `cmd_resume`'s
    # docstring gives about all three: a resumed run must not silently change
    # regime and make its own numbers incomparable.
    run.add_argument(
        "--on-foreign-commit",
        choices=bounds.FOREIGN_COMMIT_POLICIES,
        default=bounds.DEFAULT_FOREIGN_COMMIT_POLICY,
        help="what to do when something other than the harness commits in the"
        " run root during an item's landing, which a delegate has been"
        " observed doing unprompted. 'refuse' (the default) fails the item and"
        " rewinds the branch. 'record' lets the item's tick stand and corrects"
        " the record instead: commit.made reports the true span of the item's"
        " history and names the commits nobody asked for. The default was the"
        " looser one until 2026-08-06, because the only measurement of how"
        " often this happens was six of six items on a run predating both the"
        " work worktree and the COMMIT step's tool restriction, and defaulting"
        " to 'refuse' on that would have parked items at a rate nobody had"
        " measured under the code that runs now. Three runs and thirty"
        " landings later the measured rate is zero, so the stronger guarantee"
        " costs nothing an operator will meet. Pass 'record' to go back to"
        " annotating rather than failing, which is what you want if a route's"
        " CLI has no equivalent of the tool restriction that made the rate"
        " zero. Neither value affects a rewritten history (an amend, a reset,"
        " a branch move), which halts the item always: a run may choose how to"
        " attribute an extra commit and may not choose to tolerate its own"
        " history being unmade.",
    )
    run.add_argument(
        "--ceiling-unit",
        choices=bounds.CEILING_UNITS,
        default=None,
        help="the run ceiling's unit (SPEC.md §5). No default, and it must be"
        " what the backend actually charges in: 'usd' on the metered API,"
        " 'hours' or 'iterations' on a CLI subscription. Requires"
        " --ceiling-value; naming neither leaves the run with no ceiling.",
    )
    run.add_argument(
        "--ceiling-value",
        type=float,
        default=None,
        help="how much of --ceiling-unit makes one multiple. The run alerts at"
        " each multiple and is never stopped by it (SPEC.md §5).",
    )
    run.add_argument("--preset", default="full", help="autonomy preset (SPEC.md §1)")
    run.add_argument("--run-id", default=None)
    run.add_argument(
        "--detach",
        action="store_true",
        help="return immediately; the run survives this terminal (SPEC.md §7)."
        " A watcher is started alongside it, so a run that halts overnight"
        " says so instead of waiting to be found",
    )
    run.add_argument(
        "--notify-cmd",
        default=None,
        help="--detach only: a shell command the watcher feeds each alert to"
        " as one JSON line on stdin (ntfy, mail, a script). Alerts are"
        f" appended to .plimsoll/{watcher.ALERTS_FILENAME} either way, so"
        " omitting this loses nothing durable, only the notification",
    )
    run.set_defaults(func=cmd_run)

    for verb, help_text in (
        ("pause", "abandon the in-flight step and exit; the run stays open"),
        ("stop", "finish the current item, commit it, then end the run"),
    ):
        control = sub.add_parser(verb, help=help_text)
        control.add_argument("directory", help="the run's root")
        control.set_defaults(func=cmd_control)

    res = sub.add_parser("resume", help="restart a paused run's detached loop")
    res.add_argument("directory", help="the run's root")
    # No --model or --executor: both come off the run row. Letting them be
    # re-specified here would make a run's cost series span two configurations
    # while still reading as one run.
    res.add_argument(
        "--notify-cmd",
        default=None,
        help="a shell command the watcher feeds each alert to as one JSON"
        " line on stdin. Alerts are appended to"
        f" .plimsoll/{watcher.ALERTS_FILENAME} either way",
    )
    res.add_argument(
        "--max-parallel",
        type=int,
        default=None,
        help="how many independent items may run at once, as on `run`."
        " Inherited when omitted: the run row records what the original was"
        " (schema v29), so a run started with --max-parallel 4 resumes with 4."
        " A run recorded before the column existed stored nothing and resumes"
        " serial, as it always did. Pass the flag to override the recorded"
        " value either way, e.g. to retighten the ceiling on a busier machine",
    )
    res.add_argument(
        "--max-repairs",
        type=_non_negative_int,
        default=None,
        help="how many repair steps one attempt may take after a failed"
        " verify, as on `run`. Inherited when omitted. A run recorded before"
        " schema v32 stored nothing and resumes with none, as it always ran;"
        " pass the flag to give such a run the repair step, or to change the"
        " recorded value. The new value is written to the run row",
    )
    res.set_defaults(func=cmd_resume)

    find = sub.add_parser(
        "finding",
        help="record what a run established, or ruled out",
        description="Record one finding against this directory's latest run."
        " Any run: a finding is the open-mode unit of result (SPEC.md §7), and"
        " on an open run it is what `plimsoll progress` renders and what the"
        " stall check counts as progress. A closed run records findings too"
        " (5be7909), and so does a run that has already ended, because"
        " `plimsoll amend-verify` is paid for with an established finding and a"
        " verify proved wrong parks on exactly those runs. On those a finding"
        " is not progress and earns no tick; it is evidence. Every finding"
        " carries its evidence and the route that obtained it; a ruled-out one"
        " also carries the obstruction that closed the route.",
    )
    find.add_argument("directory", help="the run's root")
    # Exactly one of the two SCHEMA.md §1 statuses, and no default: an
    # unlabelled finding is not a finding, and guessing 'established' would
    # silently promote a dead end into a result.
    status = find.add_mutually_exclusive_group(required=True)
    status.add_argument(
        "--established",
        dest="status",
        action="store_const",
        const="established",
        help="the claim holds, and the evidence below is why",
    )
    status.add_argument(
        "--ruled-out",
        dest="status",
        action="store_const",
        const="ruled_out",
        help="the approach is a dead end; requires --obstruction",
    )
    # Not `required=True`: findings.record_finding already refuses these when
    # empty, with a message written for exactly this mistake. Requiring them
    # here would answer with argparse's usage text instead, and put a second
    # copy of the rule where it can drift from the first.
    find.add_argument("--claim", default="", help="one line: what is now known")
    find.add_argument(
        "--evidence",
        default="",
        help="what makes the claim true (command output, exit code, receipt)",
    )
    find.add_argument(
        "--obtained-by",
        default="",
        help="the route: which item, command or verification produced it",
    )
    find.add_argument(
        "--obstruction",
        default=None,
        help="ruled out only: what closed this route. Refused on --established",
    )
    find.add_argument(
        "--item", default=None, help="optional: the item id this came out of"
    )
    find.add_argument(
        "--supersedes",
        default=None,
        help="a finding id from this run that this one corrects. The old"
        " finding is kept but moves to FINDINGS.md's Superseded section;"
        " without this, a correction reads as a second, contradictory result",
    )
    find.set_defaults(func=cmd_finding)

    memo = sub.add_parser(
        "memo",
        help="record a durable decision, convention or architecture note",
        description="Record one memo against this directory's latest run"
        " (SPEC.md §6, notes/memory-design.md). A memo is the durable half of"
        " the memory store — decisions, conventions, architecture, cited"
        " rather than re-derived — and it carries the same evidence"
        " discipline `plimsoll finding` does: no memo without a route to its"
        " evidence, because a step that could write free text into a memory"
        " it will later be handed could talk itself into a false belief and"
        " then cite it. A memo must NOT carry a probe command — that is what"
        " `probe`/`observation` are for, and the two are deliberately"
        " unmixable: a capability claim welded to an instruction is exactly"
        " what cost fractal $77.",
    )
    memo.add_argument("directory", help="the run's root")
    memo.add_argument(
        "--scope",
        required=True,
        choices=("global", "project", "run"),
        help="SPEC.md §6's hierarchy; most specific wins at read time",
    )
    memo.add_argument(
        "--kind",
        required=True,
        choices=("decision", "convention", "architecture"),
    )
    memo.add_argument("--key", required=True, help="unique within (scope, key)")
    memo.add_argument("--body", required=True, help="what is being remembered")
    memo.add_argument(
        "--evidence",
        required=True,
        help="what makes the memo true (command output, a receipt, a finding id)",
    )
    memo.add_argument(
        "--obtained-by",
        required=True,
        help="the route: which item, command or verification produced it",
    )
    memo.add_argument(
        "--rejected",
        default=None,
        help="kind=decision: what was chosen against. Not required, but a"
        " decision without one is a weaker record",
    )
    memo.add_argument(
        "--item", default=None, help="optional: the item id this came out of"
    )
    memo.set_defaults(func=cmd_memo)

    amd = sub.add_parser(
        "amend-verify",
        help="replace a verify this run has proved wrong",
        description="The one door in the frozen checklist (SPEC.md §1). A"
        " verify is replaced, never edited: the old one and every receipt"
        " earned against it are kept, and the new row records the finding that"
        " justified it. That finding must be established, must belong to this"
        " run, and must name the verify id, because the freeze is what makes"
        " a completion count mean anything and evidence is the only thing"
        " worth opening it for. The replacement also ships a negative control"
        " and both are run before anything is written: the control must fail"
        " and neither may be unrunnable. The replacement need not pass here:"
        " an item at this door is usually parked with work still owed, and"
        " whether the new verify passes is the verify path's question.",
    )
    amd.add_argument("directory", help="the run's root")
    amd.add_argument(
        "--verify", required=True, help="the v_... id of the verify to replace"
    )
    amd.add_argument(
        "--command", required=True, help="the corrected verify command"
    )
    amd.add_argument(
        "--justified-by",
        required=True,
        help="the f_... id of an established finding of this run that names"
        " --verify and shows its premise false",
    )
    amd.add_argument(
        "--negative-control",
        required=True,
        help="a command that must exit non-zero, proving the replacement can"
        " fail (SPEC.md §3 rule 3). It is run here, before the amendment is"
        " written, and the amendment is refused if it passes",
    )
    amd.set_defaults(func=cmd_amend)

    ama = sub.add_parser(
        "amend-acceptance",
        help="replace an acceptance criterion this run has proved wrong",
        description="The same door as amend-verify, one level up. An acceptance"
        " criterion decides the run's own verdict and had none of a verify's"
        " protections: run r_43aca2c63ab3 built all eight of its items, passed"
        " fifteen of sixteen criteria, and was recorded goal_unverified by a"
        " sixteenth that printed the four modules it had found and then"
        " declared them missing. The price is a verify's price and one more:"
        " an established finding of this run naming the criterion, a negative"
        " control that is executed here and must fail, and the criterion"
        " itself must have executed at this run's ending and not passed."
        " Only the command is replaced: the criterion's text is carried"
        " forward untouched, because restating what a run is judged on is not"
        " a correction. On a run that has ended the verdict does not move: the"
        " criteria are executed again and the answer is recorded beside the"
        " ending, never in it.",
    )
    ama.add_argument("directory", help="the run's root")
    ama.add_argument(
        "--criterion",
        required=True,
        help="the a_... id of the criterion to replace, as named on the"
        " run.ended payload and on its acceptance.ran events",
    )
    ama.add_argument("--command", required=True, help="the corrected command")
    ama.add_argument(
        "--justified-by",
        required=True,
        help="the f_... id of an established finding of this run that names"
        " --criterion and shows its premise false",
    )
    ama.add_argument(
        "--negative-control",
        required=True,
        help="a command that must exit non-zero, proving the replacement can"
        " fail (SPEC.md §3 rule 3). It is run here, before the amendment is"
        " written, and the amendment is refused if it passes",
    )
    ama.set_defaults(func=cmd_amend_acceptance)

    unb = sub.add_parser(
        "unblock",
        help="release a parked item on the operator's authority",
        description="Release an item the breaker parked. Unlike amend-verify"
        " this takes no evidence, because it changes only whether the item is"
        " tried again and leaves its verify standing — a released item that"
        " fails again is re-parked. It does require a reason, recorded on the"
        " blocked.cleared event: an override nobody has to justify is one"
        " nobody will remember making.",
    )
    unb.add_argument("directory", help="the run's root")
    unb.add_argument("--item", required=True, help="the i_... id to release")
    unb.add_argument(
        "--reason", required=True, help="why this is being released, for the record"
    )
    unb.add_argument(
        "--reset-failures",
        action="store_true",
        help="also zero consecutive_failures. Off by default: the breaker is"
        " cleared by success only (SPEC.md §3), so zeroing it is right only"
        " when the failures were against something since established wrong or"
        " fixed.",
    )
    unb.set_defaults(func=cmd_unblock)

    prog = sub.add_parser("progress", help="what a run has done")
    prog.add_argument("directory")
    prog.add_argument(
        "--full",
        action="store_true",
        help="the whole ledger: every finding with its evidence and route, the"
        " goal verbatim, and each frontier item's bears-on. The default shows"
        " what changed since you last looked.",
    )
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
    except PlanError as exc:
        # The backstop, and the reason it is here rather than only at the one
        # call site: `PlanError` has nine direct subclasses (fifteen counting
        # the six §2 structural ones under `ChecklistValidationError`), raised
        # from two phases, PLAN itself and frontier growth mid-run
        # (`ClosedRunGrowth`, `RuledOutStatement`), and every one of them
        # reached the operator as a stack trace. A typed error
        # that carries a written explanation and prints a traceback instead is
        # the explanation thrown away. `cmd_run` converts the refusal it can
        # say more about into `CliError` above; everything else lands here
        # with its own message and the same exit code as every other typed
        # failure, because the operator's response is the same in both cases.
        print(f"harness: plan: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nharness: interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
