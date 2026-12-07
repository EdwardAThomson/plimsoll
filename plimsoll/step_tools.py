"""The tools a step may call, and the one door that executes them (SPEC.md §8).

Split out of ``loop.py`` (SPEC.md §11, DIVERGENCES.md D15). Two tool
definitions, the per-step availability table, and ``_dispatch_tool`` — which is
the harness-process half of the §8 blast radius and the reason this is its own
module rather than an appendix to the step runner. Every read and every write
an agent makes on the ``LoopExecutor`` path passes through ``_resolve`` and the
two refusals below, so the whole of that envelope reads in one sitting.

The masked-secret refusal sits above the per-tool branches deliberately: §8
asks for a secret that is unreachable, and a file an agent cannot read but can
overwrite is not unreachable. See ``_masked_refusal``.

The delegate path (SPEC.md §16) owns its own tool loop and reaches none of
``_dispatch_tool``; its walls are the worktree, ``safety.delegate_env`` and the
harness-side verify. It does read the *table*, through
``delegate_tool_argv``, so ``STEP_TOOLS`` is a fact about a step rather than a
fact about this module. See that function for how much of the table survives
the crossing and how much does not.

``CONTINUES_SESSION`` at the foot of the module is the same kind of thing about
the same steps: a per-step declaration, read at call time by both delegate
routes, that neither of them decides for itself. It lives here because a
harness with two rules about what a step may carry, kept in two places, is a
harness where one of them is eventually only true of one route. That is exactly
what happened to the tool table, and it is what the measurement in that
section's comment is a bill for.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from plimsoll import safety
from plimsoll.loop_errors import PathEscapesRoot, UnknownTool
from plimsoll.turn import ToolCall

READ_FILE_TOOL: dict[str, Any] = {
    "name": "read_file",
    "description": "Read a file, path relative to the worktree root.",
    "input_schema": {
        "type": "object",
        "required": ["path"],
        "properties": {"path": {"type": "string"}},
    },
}

WRITE_FILE_TOOL: dict[str, Any] = {
    "name": "write_file",
    "description": "Write a file (creating parents), path relative to the worktree root.",
    "input_schema": {
        "type": "object",
        "required": ["path", "content"],
        "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
    },
}

# COMMIT gets no tools at all: the harness makes the git commit mechanically,
# and a session that can still mutate the worktree after verify passed would
# invalidate the verify it is reporting on.
STEP_TOOLS: dict[str, tuple[dict[str, Any], ...]] = {
    "PREPARE": (READ_FILE_TOOL,),
    "EXECUTE": (READ_FILE_TOOL, WRITE_FILE_TOOL),
    "COMMIT": (),
    # EXECUTE's set, exactly, and through the same door: a repair edits the
    # tree the work phase built (`plimsoll/repair.py`), so every refusal
    # `_dispatch_tool` makes for EXECUTE (a masked secret, a write outside a
    # parallel item's part directory, a path outside the worktree) is made for
    # REPAIR by being the same code. It gets no tool EXECUTE lacks. Unlike
    # COMMIT it runs before the verify that will be gated on, not after it,
    # which is why it may write at all.
    "REPAIR": (READ_FILE_TOOL, WRITE_FILE_TOOL),
}

# ``claude --help`` on the installed CLI (2.1.221):
#
#     --tools <tools...>   Specify the list of available tools from the
#                          built-in set. Use "" to disable all tools,
#                          "default" to use all tools, or specify tool names
#                          (e.g. "Bash,Edit,Read").
#
# Read from the binary rather than assumed, and it matters which flag this is.
# ``--allowedTools`` / ``--disallowedTools`` are permission rules, and the
# delegate runs under ``--permission-mode bypassPermissions`` because a
# headless ``-p`` session has nobody to grant a permission to (see
# `executor.DelegateExecutor.run_step`); a rule the same invocation is telling
# the CLI to stop consulting is not a wall. ``--tools`` is the session's tool
# *set*: a tool that is not in it is not offered to the model at all, so there
# is no permission decision left for the bypass to reach.
DELEGATE_NO_TOOLS = ""


def delegate_tool_argv(step: str) -> tuple[str, ...]:
    """``STEP_TOOLS[step]``, as argv for a ``claude -p`` delegate (SPEC.md §16).

    The table above was consulted by exactly one of the two executors. `step.py`
    reads it and hands the model that step's tools; `executor.DelegateExecutor`
    built one argv for all three steps and never asked, so COMMIT's empty tuple
    was a fact about the harness-owned loop and false of the path every
    observation in LATER.md came from. This is the crossing, so that a step's
    tool set is declared once and both loops read the declaration.

    **How much of the table crosses, and how much cannot.** The two vocabularies
    are not the same vocabulary. ``read_file`` and ``write_file`` are this
    module's two doors; the delegate's built-in set is Read, Write, Edit, Bash,
    Glob and the rest, and Bash alone spans both of ours and neither. So a
    translation of ``PREPARE`` into ``--tools Read,Glob,Grep`` would be the
    harness inventing an equivalence it cannot check, and it would take Bash
    away from a step that today uses it to look around a repository. §16
    concedes per-step tool granularity to the delegate, and that concession
    stands for every step whose declared set is non-empty.

    What crosses is the one statement the table makes that means the same thing
    in both vocabularies: **a step that declares no tools gets none.** There is
    nothing to translate and no judgement to make. That is COMMIT, and COMMIT is
    the step the harness hands the run root, after the receipt gate has already
    passed, which is why the empty tuple was the load-bearing part of the table
    and the part that was not being carried.

    Returns argv fragments, so the assertion a test can make is against the
    constructed invocation rather than against a constant: give COMMIT a tool in
    ``STEP_TOOLS`` and this stops restricting it, which is what a copy of the
    table living in the executor would not do.

    A CLI too old to know ``--tools`` rejects the whole invocation and exits
    non-zero, which `DelegateExecutor` turns into a recorded step failure. That
    is the right way round: an unknown flag must not degrade quietly into an
    unrestricted session, because a restriction that can be absent without
    saying so is the shape of instrument this project has already shipped five
    of.
    """
    if STEP_TOOLS.get(step):
        return ()
    return ("--tools", DELEGATE_NO_TOOLS)


# ``codex exec --help`` on the installed CLI (codex-cli 0.130.0):
#
#     -s, --sandbox <SANDBOX_MODE>
#             Select the sandbox policy to use when executing model-generated
#             shell commands
#             [possible values: read-only, workspace-write, danger-full-access]
#
# Codex has no ``--tools``: there is no flag that removes a tool from its
# built-in set. So the one statement this table makes that crosses into every
# delegate vocabulary (*a step that declares no tools gets none*) crosses
# here as a filesystem policy instead of a tool list.
CODEX_WRITE_SANDBOX = "workspace-write"
CODEX_READ_ONLY_SANDBOX = "read-only"


def codex_sandbox_for(step: str) -> str:
    """``STEP_TOOLS[step]``, as a ``codex exec --sandbox`` policy (SPEC.md §16).

    The same crossing ``delegate_tool_argv`` makes, into the other CLI's
    vocabulary, and it has to be made rather than assumed: a route that ran
    every step ``workspace-write`` would hand COMMIT a session that can still
    edit the run root *after* the receipt gate has passed, which is precisely
    the defect the Claude route shipped for months and which `_unaccounted_writes`
    now backstops.

    It is not a translation of the *tools*, and does not pretend to be. Codex's
    built-in set spans this module's two doors and neither, exactly as Claude's
    does, and §16 concedes per-step tool granularity to any delegate. What is
    not conceded is the empty set, and ``read-only`` is that statement made
    about the filesystem: a session under it cannot write, so it cannot do the
    thing the empty tuple exists to prevent.

    Read from the table at call time, so giving COMMIT a tool in ``STEP_TOOLS``
    stops this restricting it, which a constant local to the Codex module
    would not do.
    """
    if STEP_TOOLS.get(step):
        return CODEX_WRITE_SANDBOX
    return CODEX_READ_ONLY_SANDBOX


# The steps that continue the session the step before them opened, on the two
# routes that have a session at all. The API routes hold none: `LoopExecutor`
# builds a new ``Turn`` from the payload for every step, which is SPEC.md §4's
# original claim, and this narrows the delegate towards it rather than away.
#
# **Measured, not reasoned into.** Two live runs of one prompt on one pinned
# harness, ``r_82a8ccd47e77`` and ``r_248706c5cd37``, differing in one variable:
# ``--step-model COMMIT=claude-haiku-4-5``. Haiku is exactly 5x cheaper than
# Opus on input and on output, so a model swap can move a step's cost by at most
# 5x. COMMIT's moved by 10.4x ($1.344 to $0.129 a step), and its *input* halved,
# 136,590 tokens a step to 66,852, which no model swap can do at all. A session
# is bound to the model it was opened on, so the tiered COMMIT could not resume
# and started fresh: it stopped paying to re-establish the whole accumulated
# PREPARE and EXECUTE transcript in order to write two sentences of prose. On
# the baseline run that transcript was 37% of the entire bill for 1.8% of the
# output. Roughly half of the observed saving is therefore structural and is
# available at any model tier, which is what this declaration takes.
#
# COMMIT does not need the transcript, and every route that never had one is the
# evidence: the harness-owned loop has always run COMMIT with no history and
# writes commit bodies with it. What COMMIT needs is data, and it is handed all
# of it, pinned (goal, item, verify commands and ids, memory index, findings,
# blocked items) plus a carry that is the staged diff stat, the verify outcome
# and EXECUTE's closing note (`loop._land_phase`). The note is the part that had
# to be added: EXECUTE has always been asked for one and, until this changed,
# nothing ever read it, because on the one route anybody was watching a resumed
# session made it look redundant.
#
# PREPARE is absent for the older reason, and that reason is untouched: every
# attempt begins there, so a session opened by a previous attempt (whose
# worktree has since been reset to the last commit) or by another item is never
# continued. Per-item freshness survives delegation; what it now means is that
# an attempt's session spans its work phase and stops at the landing.
#
# EXECUTE stays, and the absence of evidence is the argument. PREPARE and
# EXECUTE share a worktree, a tree they have both just read and one intent;
# EXECUTE's carry is a summary of PREPARE's plan rather than the plan; and
# nothing measured says that hand-off is waste. Removing it would be a second,
# larger change wearing this one's evidence.
#
# REPAIR joins it (2026-12-07), on EXECUTE's argument and with EXECUTE's
# caveat. It is a work step of the same attempt in the same worktree, it runs
# only when the session it continues finished by itself, and what it is being
# asked to do is change work that session wrote: a fresh session would spend
# its first minutes re-reading sixteen files to learn what the resumed one
# already holds, which is the cost the step exists to avoid. That is reasoned,
# not measured. No run has yet priced a resumed repair against a fresh one,
# and the COMMIT measurement above is the standing reminder that a resume can
# cost more than it saves; if a run shows that here, removing the word is the
# whole change. Nothing crosses an attempt either way: PREPARE drops the id.
CONTINUES_SESSION: frozenset[str] = frozenset({"EXECUTE", "REPAIR"})


def session_to_resume(step: str, session_id: str | None) -> str | None:
    """``session_id`` if ``step`` continues it, ``None`` if it starts fresh.

    Both delegate routes ask this and neither decides for itself. What each
    then emits is its own vocabulary and stays its own business: ``--resume
    <id>`` for ``claude -p``, the positional ``exec resume <ID>`` for
    ``codex``, which is the same split `delegate_tool_argv` and
    `codex_sandbox_for` make for the tool set.

    Returns the id rather than a boolean so a caller has one value to test and
    cannot end up resuming an id it read somewhere else, and reads
    ``CONTINUES_SESSION`` at call time so the declaration moves the
    invocations rather than being copied into them.
    """
    return session_id if step in CONTINUES_SESSION else None


def _masked_refusal(rel: str, tool: str) -> str:
    """Why a masked secret is refused, in terms of the door being knocked on.

    SPEC.md §8's rule is not "the agent will not read it" but "the agent
    cannot": the file is *unreachable*, and the reference pattern it cites
    (NanoClaw's shadow-mount over ``/dev/null``) is unreachable in both
    directions, since a shell read sees an empty file and a shell write lands
    in ``/dev/null`` while the real secret survives. ``safety.sandboxed_argv``
    implements exactly that, so the shell door has always been closed to
    writes as well as reads. This door reads and writes in the harness
    process, where no mount reaches, so it can only refuse, and D11 closed
    only its read half, leaving a secret an agent could not read but could
    destroy.

    Destroy is the right word and is why the write half is not a smaller
    version of the read half. A leaked ``.env`` is recovered by rotating a
    key. An overwritten one is not recovered at all: it is untracked, so
    ``repo.reset_worktree``'s ``git reset --hard`` will not restore it and its
    ``git clean -fd`` will not even notice it, and the harness holds no other
    copy. The agent likely to do it is careless rather than hostile: a
    hostile one has the shell, and the shell door is shut.

    Returned rather than raised, following the read half (D11) and the
    part-scope refusal below: a plausible thing the agent must not be allowed
    to do is not the malformed request ``PathEscapesRoot`` answers, so the
    step is told why, spends no requery, and carries on.
    """
    common = (
        f"refused: {rel!r} is a masked secret (SPEC.md §8); the harness"
        " makes it unreachable to shell commands"
    )
    if tool == "write_file":
        return (
            f"{common} and this tool will not overwrite it either. It is"
            " untracked, so an overwrite would survive every worktree reset"
            " with no copy left anywhere. Continue without writing it."
        )
    return (
        f"{common} and this tool will not read it either. Continue without"
        " its contents."
    )


def _resolve(root: Path, rel: str) -> Path:
    root = root.resolve()
    resolved = (root / rel).resolve()
    if resolved != root and root not in resolved.parents:
        raise PathEscapesRoot(f"{rel!r} resolves outside the worktree root")
    return resolved


def _dispatch_tool(
    root: Path,
    allowed: frozenset[str],
    call: ToolCall,
    *,
    write_scope: str | None = None,
) -> str:
    """Execute one tool call; the result string goes back into the session.

    ``write_scope`` is the parallel item's ``parts/<item_id>`` (``None`` for a
    serial item, which may write anywhere in the worktree it commits whole).
    A write outside it is refused rather than performed, because performing it
    is the worse outcome: the item's commit is scoped to that directory, so
    the file would be committed by nobody and deleted by the next worktree
    reset, and the agent would have been told the write succeeded.
    """
    if call.name not in allowed:
        raise UnknownTool(f"tool {call.name!r} is not available to this step")
    rel = str(call.arguments["path"])
    path = _resolve(root, rel)
    # SPEC.md §8: the secret must be unreachable, not merely unread, and
    # unreachable in both directions, which is what the bind mount the shell
    # door uses already gives it. Checked here, above the per-tool branches,
    # rather than inside `read_file`: D11 put it in that branch and the write
    # branch below therefore let an agent destroy the file it could not read.
    # Any tool this module grows that names a path meets the check too, which
    # is the property that made the asymmetry possible in the first place.
    # Both doors read safety.MASKED_FILENAMES, and the refusal is never gated
    # on sandbox_available(): the shell path degrades to an unsandboxed shell
    # on a kernel without user namespaces, and inheriting that degradation
    # would reopen the hole. See `_masked_refusal` for why it is returned
    # rather than raised (DIVERGENCES.md D11).
    if safety.is_masked_path(root, rel):
        return _masked_refusal(rel, call.name)
    if call.name == "read_file":
        try:
            return path.read_text(encoding="utf-8")
        except OSError as exc:
            return f"error: {exc}"
    if write_scope is not None and not path.is_relative_to(
        (Path(root) / write_scope).resolve()
    ):
        # Refused, not raised, for the reason the masked-secret refusal above
        # is: the step is told at the moment it tries, in terms it can act on,
        # and carries on. Reads are untouched: an item confined to one
        # directory for its *writes* still has to read the repository to do
        # any work worth doing.
        return (
            f"refused: {rel!r} is outside {write_scope}/, which is the only"
            " directory this item's commit takes. This item runs alongside"
            " other items, so the harness commits and resets one directory per"
            " item; a file written anywhere else is committed by nobody and"
            " deleted by the next worktree reset, with nothing left to show it"
            f" existed. Write it under {write_scope}/ instead."
        )
    content = str(call.arguments["content"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return f"wrote {len(content.encode('utf-8'))} bytes to {path.relative_to(root)}"
