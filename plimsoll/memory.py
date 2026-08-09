"""The memory store: ``probe`` / ``observation`` / ``memo`` (SPEC.md §6, schema v22).

``notes/memory-design.md`` is the design this implements, and its 2026-08-04
re-grounding is what fixes the shape below. Three ideas, in the order the
design note settles them:

**The probe travels with the value, and the value is not read as an input**
(§4.1's ownership inversion). ``probe`` is the durable object — the *command*
is what stays true, because a command that re-derives a fact keeps working
when the fact changes. ``observation`` is a dated reading of one, append-only,
valid for the run that took it. This is the third instance of that shape in
the tree, not the first: ``capacity.Capacity.pinned`` and
``interpret.run_acceptance`` both already ship it, for the machine's capacity
and the goal's own criteria respectively.

**The columns are disjoint, and that is the whole defence against a fact
welded to an instruction** (§4.2). ``probe`` has ``command`` and no ``body``;
``memo`` has ``body`` and no ``command``. Mirrored one layer up: the two
writer functions below, :func:`register_probe` and :func:`record_memo`, do
not accept each other's fields at all, so passing a probe's ``command`` to
:func:`record_memo` (or a memo's ``body`` to :func:`register_probe`) is not a
validation failure, it is a ``TypeError`` from the call itself — the same
"make the wrong thing unrepresentable rather than detected" move the schema
already makes, one layer closer to the caller.

**An unobserved probe renders as unobserved, never as its last known value**
(§4.3). :func:`render_index_body` is what closes the frozen-document route
(R3 in the design note's §1): the index is a rendering of *this run's*
observations, the same way ``FINDINGS.md`` is a rendering of ``finding``.

Two re-probe call sites (§4.4, corrected 2026-08-04 costing): the toolchain
preflight's park decision (:func:`recheck_absent`, wired at
``plimsoll/loop.py``'s ``run_item``) and the ``plimsoll finding`` CLI path's
``ruled_out`` gate (:func:`probes_contradicting_absence`, wired in
``plimsoll/cli.py``'s ``cmd_finding``). Both borrow ``verify._run_shell``
lazily, exactly as ``amend.py`` does, so a probe is judged in the same
envelope — and under the same recorded ``run.verify_shell`` — as the verify
path it exists to keep honest.
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

from plimsoll import environment as env_probe
from plimsoll.events import append_event
from plimsoll.findings import field_lines
from plimsoll.interpret import RefusingHumanOverwrite, render_stamp
from plimsoll.survey import parse_stamp

__all__ = [
    "MEMORY_FILENAME",
    "PROBE_SCOPES",
    "MEMO_SCOPES",
    "MEMO_KINDS",
    "MemoryError",
    "UnknownScope",
    "UnknownMemoKind",
    "EmptyMemoField",
    "DuplicateMemoKey",
    "register_probe",
    "record_memo",
    "observe",
    "observe_environment",
    "recheck_absent",
    "probes_contradicting_absence",
    "render_index_body",
    "write_memory_index",
]

MEMORY_FILENAME = "MEMORY.md"

# SPEC.md §6's hierarchy ([Gemini CLI]), most specific wins. Declined
# alternative: per-repository scoping (DESIGN-DEBT.md's memory axis
# recommended it; the operator's resolution keeps this axis instead — see
# notes/memory-design.md §9.1's amendment). What gives 'global'/'project' a
# cross-run mechanism in *this* build without a second store: `state.db`
# lives under the target repository's `.plimsoll/`, and a second `plimsoll
# run` invoked against the same directory shares the same database, so a
# 'global' or 'project' scoped memo written by one run is already visible to
# the next one. 'run' scope is filtered to the current run_id at read time
# (see `render_index_body`); the other two are not filtered by run at all.
PROBE_SCOPES = ("global", "project", "run")
MEMO_SCOPES = PROBE_SCOPES
MEMO_KINDS = ("decision", "convention", "architecture")

# Read-time precedence for `render_index_body`'s most-specific-wins merge.
_SCOPE_RANK = {"global": 0, "project": 1, "run": 2}

# `-n` isn't available here (a probe must actually run), so this is a wall
# clock bound rather than a parse-only one; `verify._run_shell`'s own
# `timeout_s` parameter is what enforces it. Sized like `verify.py`'s syntax
# check: a probe is meant to be `command -v x` or `uname -sr`, not a build.
DEFAULT_PROBE_TIMEOUT_S = 15

# No prior observation exists to compare against — distinct from "the prior
# observation's value was None (absent)", which is a real value to diff
# against. `object()` rather than `None` so the two cannot be confused.
_NO_PRIOR = object()


class MemoryError(Exception):
    """Base for memory-store failures — always typed, never a silent fallback."""


class UnknownScope(MemoryError):
    """``scope`` is not one of SPEC.md §6's three."""


class UnknownMemoKind(MemoryError):
    """``kind`` is not one of the SCHEMA.md §1 memo kinds."""


class EmptyMemoField(MemoryError):
    """A required memo field is empty or not a string."""


class DuplicateMemoKey(MemoryError):
    """``UNIQUE (scope, key)`` already holds a row; this is not a correction path."""


def _require_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EmptyMemoField(f"memo {name} must be a non-empty string")
    return value.strip()


def probe_id(scope: str, name: str) -> str:
    """Mechanical, deterministic from ``(scope, name)`` — never model-chosen.

    Deterministic on purpose: :func:`register_probe` is called every run for
    every environment fact, and a stable id is what lets the same probe be
    *updated* (its command may legitimately change — environment.py rewrites
    a volatile path to a bare name, for instance) rather than duplicated.
    """
    digest = hashlib.sha256(f"{scope}:{name}".encode()).hexdigest()
    return f"p_{digest[:12]}"


def _observation_id(run_id: str, probe_id_: str, seq: int) -> str:
    digest = hashlib.sha256(f"{run_id}:{probe_id_}:obs:{seq}".encode()).hexdigest()
    return f"o_{digest[:12]}"


def _memo_id(run_id: str, seq: int) -> str:
    digest = hashlib.sha256(f"{run_id}:memo:{seq}".encode()).hexdigest()
    return f"m_{digest[:12]}"


def register_probe(conn: sqlite3.Connection, *, scope: str, name: str, command: str) -> str:
    """Register a probe, or update its command if this ``(scope, name)`` exists.

    No ``body`` parameter exists on this function at all — §4.2's disjoint
    columns, enforced at the call boundary rather than only in the schema.
    Idempotent by construction (:func:`probe_id` is deterministic), which is
    what lets ``observe_environment`` re-register every environment fact on
    every run without minting a duplicate probe each time.
    """
    if scope not in PROBE_SCOPES:
        raise UnknownScope(f"probe scope must be one of {PROBE_SCOPES}, got {scope!r}")
    if not isinstance(name, str) or not name.strip():
        raise MemoryError("probe name must be a non-empty string")
    if not isinstance(command, str) or not command.strip():
        raise MemoryError("probe command must be a non-empty string")
    pid = probe_id(scope, name)
    with conn:
        conn.execute(
            "INSERT INTO probe (id, scope, name, command) VALUES (?, ?, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET command = excluded.command",
            (pid, scope, name.strip(), command.strip()),
        )
    return pid


def record_memo(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    *,
    scope: str,
    kind: str,
    key: str,
    body: str,
    evidence: str,
    obtained_by: str,
    item_id: str | None = None,
    rejected: str | None = None,
    recorded_at: int,
) -> str:
    """Insert one ``memo`` row; return the mechanical memo id.

    No ``command`` parameter exists on this function — §4.2's disjoint
    columns, mirrored at the call boundary the way :func:`register_probe`'s
    signature mirrors it from the other side.

    ``evidence``/``obtained_by`` are required and non-empty, matching
    ``finding``'s pattern exactly (operator decision, notes/memory-design.md
    §9.3): a step that could write free text into a memory it will later be
    handed could talk itself into a false belief and then cite it.

    ``memo.recorded`` (schema v30) is emitted after the insert, closing the
    open question this docstring carried from v22: every other durable write
    has an event, and a memo was invisible to the stream a watcher audits
    (review feedback, 2026-08-08). It carries ``{scope, kind, key}``, the
    identity rather than the body, and lands after the row's own transaction
    the way ``finding.recorded`` does. `stall`'s definition of a result
    deliberately remains ``finding.recorded`` alone: a memo records a
    decision, not progress toward the goal.
    """
    if scope not in MEMO_SCOPES:
        raise UnknownScope(f"memo scope must be one of {MEMO_SCOPES}, got {scope!r}")
    if kind not in MEMO_KINDS:
        raise UnknownMemoKind(f"memo kind must be one of {MEMO_KINDS}, got {kind!r}")
    key = _require_text(key, "key")
    body = _require_text(body, "body")
    evidence = _require_text(evidence, "evidence")
    obtained_by = _require_text(obtained_by, "obtained_by")
    if rejected is not None:
        rejected = _require_text(rejected, "rejected")

    (seq,) = conn.execute("SELECT COUNT(*) FROM memo WHERE run_id = ?", (run_id,)).fetchone()
    mid = _memo_id(run_id, seq)
    try:
        with conn:
            conn.execute(
                "INSERT INTO memo (id, scope, kind, key, body, evidence, obtained_by,"
                " rejected, run_id, item_id, recorded_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    mid,
                    scope,
                    kind,
                    key,
                    body,
                    evidence,
                    obtained_by,
                    rejected,
                    run_id,
                    item_id,
                    recorded_at,
                ),
            )
    except sqlite3.IntegrityError as exc:
        raise DuplicateMemoKey(
            f"memo {scope}:{key!r} is already recorded; UNIQUE (scope, key) refuses"
            " a second row rather than silently shadowing the first — this is not"
            " a correction path, so pick a different key or record a distinct one"
        ) from exc
    append_event(
        conn,
        path,
        run_id,
        "memo.recorded",
        item_id=item_id,
        data={"scope": scope, "kind": kind, "key": key},
    )
    return mid


# --- observation --------------------------------------------------------


def _run_probe_command(
    command: str, root: Path, shell: str, timeout_s: int
) -> tuple[int, str]:
    """Execute one probe command in the run's own verify envelope.

    Imported inside the function, as ``amend._prove`` imports
    ``loop._run_shell``: ``verify`` is reached from ``loop`` and this module
    is reached from ``payload``/``cli``, and a top-level import risks exactly
    the cycle ``amend.py``'s comment names. Borrowing the real function rather
    than a second copy is the point — a probe judged under a different
    interpreter from the one the verify path executes under is not a probe of
    the same command (operator decision, notes/memory-design.md §9.9).
    """
    from plimsoll.verify import _run_shell

    return _run_shell(command, root, timeout_s, shell=shell)


def _latest_prior_value(conn: sqlite3.Connection, run_id: str, probe_id_: str):
    """The newest observation of this probe from a run other than this one.

    ``_NO_PRIOR`` when none exists — the first-ever observation of a probe has
    nothing to contradict. Ordered by the *run's* start, not the observation's
    own timestamp: two runs sharing one ``state.db`` (the same target
    directory, invoked twice) may be driven with clocks that are not
    perfectly ordered against each other, but ``run.started_at`` is the
    field every other "which run is newer" question in this codebase already
    answers from.
    """
    row = conn.execute(
        "SELECT o.value FROM observation o JOIN run r ON r.id = o.run_id"
        " WHERE o.probe_id = ? AND o.run_id != ?"
        " ORDER BY r.started_at DESC, o.observed_at DESC LIMIT 1",
        (probe_id_, run_id),
    ).fetchone()
    return _NO_PRIOR if row is None else row[0]


def observe(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    probe_row: tuple[str, str, str, str],
    root: Path,
    shell: str,
    *,
    now: int,
    timeout_s: int = DEFAULT_PROBE_TIMEOUT_S,
) -> dict:
    """Run one probe fresh, record the observation, flag a contradiction.

    ``probe_row`` is ``(id, scope, name, command)`` — the shape every reader
    below gets back from a plain ``SELECT``. Returns
    ``{"id", "value", "exit_code"}``.

    Absence is a fact, environment.py's own convention (its docstring: "the
    probe for an absent tool is the one whose failure is the fact"): a
    non-zero exit records ``value=None`` rather than raising.

    Emits ``memory.contradicted`` with ``{probe, was, now}`` when this run's
    value differs from the newest prior observation of the same probe
    recorded in this database. The negative control is structural, not an
    afterthought: an unchanged value takes the same code path and simply
    never reaches the ``!=`` that would fire it.
    """
    pid, _scope, name, command = probe_row
    exit_code, output = _run_probe_command(command, root, shell, timeout_s)
    value = output.strip() if exit_code == 0 else None

    prior = _latest_prior_value(conn, run_id, pid)

    (seq,) = conn.execute(
        "SELECT COUNT(*) FROM observation WHERE probe_id = ? AND run_id = ?",
        (pid, run_id),
    ).fetchone()
    oid = _observation_id(run_id, pid, seq)
    with conn:
        conn.execute(
            "INSERT INTO observation (id, probe_id, run_id, value, exit_code,"
            " observed_at) VALUES (?, ?, ?, ?, ?, ?)",
            (oid, pid, run_id, value, exit_code, now),
        )

    if prior is not _NO_PRIOR and prior != value:
        append_event(
            conn,
            path,
            run_id,
            "memory.contradicted",
            data={"probe": name, "was": prior, "now": value},
        )

    return {"id": oid, "value": value, "exit_code": exit_code}


def observe_environment(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    root: Path,
    shell: str,
    *,
    now: int,
    facts=None,
) -> tuple[dict, ...]:
    """Register and observe every ``plimsoll/environment.py`` fact, at run start.

    SPEC.md §6's mandatory first-step-of-every-run re-probe, wired from
    ``plimsoll/cli.py``'s ``cmd_run`` alongside ``_commit_preamble``.
    ``environment.py`` already probes fresh with no cache (R1 is closed
    there, per the design note's 2026-08-04 correction to its own §1); what
    this adds is a durable identity for each fact (a ``probe`` row, stable
    across runs by ``(scope, name)``) and a record of *this* run's reading
    (an ``observation`` row), which is what lets a later run tell whether the
    world moved.

    ``scope='run'`` for every environment fact: they describe the machine
    executing this run, not a decision about the project, so 'run' is the
    honest scope even though the underlying ``probe`` row (keyed by name) is
    in fact durable across every run sharing this database — the *reading*
    is what is run-scoped, not the probe.
    """
    facts = env_probe.probe() if facts is None else facts
    results = []
    for fact in facts:
        pid = register_probe(conn, scope="run", name=fact.name, command=fact.probe)
        results.append(
            observe(conn, path, run_id, (pid, "run", fact.name, fact.probe), root, shell, now=now)
        )
    return tuple(results)


# --- re-probe at the moment of consequence -------------------------------


def _find_probe(conn: sqlite3.Connection, name: str) -> tuple[str, str, str, str] | None:
    """The most specific registered probe named ``name``, or ``None``.

    Most-specific-wins, the same precedence ``render_index_body`` uses for a
    memo key: a 'run' scoped probe of this name outranks a 'project' one,
    which outranks a 'global' one.
    """
    rows = conn.execute(
        "SELECT id, scope, name, command FROM probe WHERE name = ?", (name,)
    ).fetchall()
    if not rows:
        return None
    return max(rows, key=lambda row: _SCOPE_RANK.get(row[1], -1))


def recheck_absent(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    root: Path,
    shell: str,
    names,
    *,
    now: int,
    timeout_s: int = DEFAULT_PROBE_TIMEOUT_S,
) -> tuple[str, ...]:
    """Re-probe every name in ``names`` with a registered probe; return what stays missing.

    Wired at the toolchain preflight's park decision (SPEC.md §6's
    re-probe-at-consequence rule, first site; ``plimsoll/loop.py``'s
    ``run_item``). ``toolchain.missing_binaries`` already re-derives fresh
    with no cache, so R1 (the record went stale) is not the bug being fixed
    here — the design note's 2026-08-04 correction says so explicitly. What
    this adds: a name with a registered probe is re-checked through the probe
    registry and the run's own verify-shell envelope rather than a bare
    ``shutil.which``, and the reading is *recorded* — an ``observation``, and
    a ``memory.contradicted`` event if it flipped since the last time this
    probe was read — instead of a check that leaves no trace at all.

    A name with no registered probe is left in the returned tuple exactly as
    ``toolchain`` found it: there is nothing more authoritative here to ask,
    and inventing an answer would be the opposite failure, a false "present"
    from a probe that never ran.
    """
    still_missing = []
    for name in names:
        row = _find_probe(conn, name)
        if row is None:
            still_missing.append(name)
            continue
        result = observe(conn, path, run_id, row, root, shell, now=now, timeout_s=timeout_s)
        if result["exit_code"] != 0:
            still_missing.append(name)
    return tuple(still_missing)


def probes_contradicting_absence(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    root: Path,
    shell: str,
    text: str,
    *,
    now: int,
    timeout_s: int = DEFAULT_PROBE_TIMEOUT_S,
) -> tuple[str, ...]:
    """Names of registered probes mentioned in ``text`` that observe present right now.

    Wired before a ``ruled_out`` finding citing an environmental obstruction
    is recorded (SPEC.md §6's re-probe-at-consequence rule, second site;
    ``plimsoll/cli.py``'s ``cmd_finding``). The mention check is the same
    mechanical substring test ``amend._justifying_finding`` already uses for
    "does this finding name this verify" — not a judgement about relevance,
    just whether the claim being recorded is *about* something this run has
    a probe for.

    A non-empty return is fractal's failure caught at the write boundary
    rather than after the fact: an obstruction naming a capability that a
    fresh probe now finds present is exactly the belief SPEC.md §6 exists to
    keep out of durable storage, so the caller refuses the write rather than
    merely flagging it once recorded (§4.5's "flag, do not repair" is about a
    *stored* claim that later turns out to be false; this is about a claim
    that would already be false the moment it is written).
    """
    names = {row[0] for row in conn.execute("SELECT DISTINCT name FROM probe")}
    mentioned = sorted(name for name in names if name and name in text)
    present = []
    for name in mentioned:
        row = _find_probe(conn, name)
        if row is None:
            continue
        result = observe(conn, path, run_id, row, root, shell, now=now, timeout_s=timeout_s)
        if result["exit_code"] == 0:
            present.append(name)
    return tuple(present)


# --- read-time: the index --------------------------------------------------


def render_index_body(conn: sqlite3.Connection, run_id: str) -> str:
    """The index handed to a step: durable memos in scope, then this run's probes.

    Most-specific-wins across scope for a repeated memo key ([Gemini CLI]
    hierarchy, SPEC.md §6): when the same key is recorded at more than one
    scope, 'run' beats 'project' beats 'global'. A 'run' scoped memo from a
    *different* run in this same database does not apply here and is
    excluded before the merge — 'project'/'global' rows are not filtered by
    run, which is what gives them a cross-run mechanism at all in this build
    (see the module docstring).

    A probe with no observation *this run* renders ``UNOBSERVED``, never its
    last known value (§4.3): this is what closes the frozen-document route
    (R3) the design note's §1 traces — the index is a rendering of a probe
    result taken this run, in the same way ``FINDINGS.md`` is a rendering of
    the ``finding`` table, never a cache of what used to be true.
    """
    memo_rows = conn.execute(
        "SELECT scope, kind, key, body, rejected, run_id FROM memo ORDER BY key"
    ).fetchall()
    by_key: dict[str, tuple[int, str, str, str, str | None]] = {}
    for scope, kind, key, body, rejected, memo_run_id in memo_rows:
        if scope == "run" and memo_run_id != run_id:
            continue
        rank = _SCOPE_RANK[scope]
        if key not in by_key or rank > by_key[key][0]:
            by_key[key] = (rank, scope, kind, body, rejected)

    lines = ["# Memory", "", "## Memos", ""]
    if not by_key:
        lines += ["No memos recorded.", ""]
    else:
        for key in sorted(by_key):
            _, scope, kind, body, rejected = by_key[key]
            lines.append(f"### {key} [{kind}, {scope}]")
            lines.append("")
            lines += field_lines("body", body)
            if rejected:
                lines += field_lines("rejected", rejected)
            lines.append("")

    lines += ["## Probes (this run's observations)", ""]
    probe_rows = conn.execute("SELECT id, scope, name, command FROM probe ORDER BY name")
    probe_rows = probe_rows.fetchall()
    if not probe_rows:
        lines += ["No probes registered.", ""]
    else:
        for pid, _scope, name, command in probe_rows:
            obs = conn.execute(
                "SELECT value, exit_code FROM observation"
                " WHERE probe_id = ? AND run_id = ? ORDER BY observed_at DESC LIMIT 1",
                (pid, run_id),
            ).fetchone()
            if obs is None:
                lines.append(f"- {name}: UNOBSERVED — run: `{command}`")
                continue
            value, exit_code = obs
            shown = value if value is not None else "ABSENT"
            lines.append(f"- {name}: {shown}   (probe: `{command}`, exit {exit_code})")

    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines) + "\n"


def write_memory_index(
    conn: sqlite3.Connection, run_id: str, *, root: str | Path, generated_at: str
) -> Path:
    """Regenerate ``<root>/MEMORY.md`` whole, under §2's stamp discipline.

    Same convention ``FINDINGS.md`` and ``DEVLOG.md`` already follow
    (``plimsoll.findings``, schema v18's doctrine): regenerated whole from the
    tables on every call, provenance-stamped, refuses to overwrite a
    human-authored file.
    """
    path = Path(root) / MEMORY_FILENAME
    if path.exists() and parse_stamp(path.read_text(encoding="utf-8")) is None:
        raise RefusingHumanOverwrite(
            f"{path} exists without a valid provenance stamp — human-authored,"
            " read-only"
        )
    stamp = render_stamp(run_id, generated_at, regenerable=True)
    path.write_text(stamp + "\n" + render_index_body(conn, run_id), encoding="utf-8")
    return path
