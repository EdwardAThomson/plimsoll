"""Per-item loop — PREPARE → EXECUTE → COMMIT, fresh session per step (core-plan #11).

SPEC.md §4's biggest single change: each step gets a **fresh session with an
explicit context payload**. The step declares what it needs; the harness
assembles it. Leak-proofing is a property of construction, not discipline —
``run_step`` builds a new ``Turn`` from nothing but the payload's rendered
text, so a large read in PREPARE dies with PREPARE's session and cannot be
re-billed by every later call (fractal measured that tax at 10×).

The payload's pinned set (§4, exempt from any future condenser): the frozen
goal, the current item with its verify and state, and the open blocked items.
Step-specific carry is an explicit string — EXECUTE gets PREPARE's returned
note, never its transcript; COMMIT gets the staged diff stat and verify
outcome only.

No REVIEW step: PLAN.md §5 ships three steps in 1a, deliberately. The COMMIT
session summarizes for the commit body; the git commit itself is made
mechanically by the harness, citing the item id, as ``plimsoll <noreply>``
and never signed (SPEC.md §9, core-plan #13).

Bounds (core-plan #14, SPEC.md §3 table + §5) are enforced here at their
seams: ``run_step`` caps tool calls at 25 and requeries at 3 — on either
limit it autosubmits (tells the model the budget is gone and returns its
final text) — and wraps every ``send()`` in the §4 response ladder
(``_send_on_ladder``, 1b-14): bounded backoff for ``TransientBackendError``
(a rate limit is transport weather, never an item attempt), one
condense-and-retry for ``ContextOverflow``, credential rotation for
``AuthFailure`` (exhausted → the item parks ``blocked``), and a recorded
model fallback on repeated hard failure. ``run_item`` refuses to claim past the run's
``ceil(1.5 × items)`` iteration budget and checks the item ceiling after
every step, aborting the item immediately on a trip rather than winding
down through the remaining, more expensive steps (§5). That ceiling is in
whichever unit the run's backend charges in (``bounds.item_ceiling``):
dollars on a metered backend, wall-clock on a subscription one, where the
reported dollars are notional. A trip parks the item ``blocked(sticky)`` —
re-running an item into the same bound is the one response guaranteed not
to work. Garbage tool calls
(unknown tool, malformed arguments) are fed back as tool-result errors and
counted as requeries — "the model produced garbage" is not "the task
failed" — while ``PathEscapesRoot`` stays a hard raise: that is the §8
safety envelope, not model garbage.

Ticks are receipt-gated (core-plan #12): every verify execution writes a
receipt (``plimsoll.receipts``), and ``_tick`` runs only behind a
``check_gate`` verdict of ``ok`` — exit 0 with a current ``tree_sha`` and,
where defined, a failing negative control. Exit 2 routes to
``blocked(sticky)`` without failing (SPEC.md §3 on-verify rule 1); an
assertion-count drop or a passing control halts the item sticky, because a
retry would just re-run the same lying verify.

Timestamps are parameters, never clocked here (project convention).
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from plimsoll import (
    audit,
    blocked,
    bounds,
    isolation,
    queue,
    receipts,
    safety,
    scope,
    toolchain,
)
from plimsoll.db import LIVE_VERIFY_SQL
from plimsoll.events import append_event
from plimsoll.findings import fence_for
from plimsoll.interpret import RefusingHumanOverwrite
from plimsoll.turn import (
    AuthFailure,
    Backend,
    ContextOverflow,
    ToolCall,
    TransientBackendError,
    Turn,
    Usage,
)

if TYPE_CHECKING:
    from plimsoll.executor import Executor

STEPS = ("PREPARE", "EXECUTE", "COMMIT")

# SPEC.md §4: past the bounded in-conversation backoff, transport exhaustion
# abandons the attempt (release semantics — nothing failed) with this reason
# prefix. The retry reads the prefix back to skip the worktree reset, so work
# the model already wrote survives; SCHEMA.md pins the attempt outcomes, and
# 'abandoned' + this prefix is how exhaustion rides them without a migration.
TRANSPORT_EXHAUSTED = "transport exhausted"


class LoopError(Exception):
    """Base for per-item-loop failures — always typed, never a silent fallback."""


class UnknownStep(LoopError):
    """Step name is not one of PREPARE / EXECUTE / COMMIT."""


class UnknownTool(LoopError):
    """The model called a tool the step was not given."""


class PathEscapesRoot(LoopError):
    """A tool path resolved outside the worktree — refused, §8 blast radius."""


class NotReady(LoopError):
    """``run_item`` was handed an item that is not ``ready``."""


class EmptyExtraction(LoopError):
    """Zero extractable actions, twice in one step (SPEC.md §3, 1b-9).

    ``[Aider]`` met a model answering in the wrong modality, extracted
    nothing, and exited clean with an empty patch. Here that is an error:
    ``run_step`` requeries once naming the expected form, and a second empty
    reply raises this — carrying the truncated raw response, so the recorded
    failure logs what the model actually said, not just that it said nothing.
    """

    def __init__(self, raw: str) -> None:
        super().__init__(f"empty extraction after requery: {raw}")
        self.raw = raw


@dataclass(frozen=True)
class BlockedEntry:
    """One open blocked item, pinned so the loop cannot re-attempt a park."""

    item_id: str
    block_kind: str
    reason: str


# How much of a failing verify's recorded output a retry's prompt carries.
# `receipts.OUTPUT_TAIL_CHARS` (8000) is sized for a human reading BLOCKED.md
# once; this slice is pinned context (SPEC.md §4), so it is re-billed on every
# step of every retry and takes the shorter tail from the same end.
RETRY_OUTPUT_CHARS = 2000


@dataclass(frozen=True)
class PriorAttempt:
    """What the last ended attempt of this item left behind, for the retry.

    ``kind`` is ``'failed'`` (a recorded failure, with the retry ladder's
    position in ``attempt_no``/``limit``) or ``'interrupted'`` (a
    transport-exhausted abandon: §4 release semantics, nothing failed and
    nothing was judged). The two must never render as each other: telling a
    resume that a verify failed would send it hunting a failure that did not
    happen, which is the same lie as telling a fresh item it is a retry.

    ``verify_id``/``command``/``exit_code``/``output`` are populated only when
    the prior attempt died on a verify and a failing receipt for that attempt
    exists. A failure can also be an empty extraction or a doc-audit miss,
    where ``error`` is the whole of what is known and there is no verify to
    name.
    """

    kind: str
    attempt_no: int = 0
    limit: int = 0
    error: str = ""
    verify_id: str = ""
    command: str = ""
    exit_code: int | None = None
    output: str = ""
    output_chars: int = 0  # what the receipt recorded, before this slice
    output_truncated: bool = False  # ...and whether that record was itself a tail
    suspect: str | None = None  # queue.verify_looks_suspect's own words


@dataclass(frozen=True)
class PinnedContext:
    """SPEC.md §4's exempt-from-condensing set — present in every payload."""

    goal: str
    item_id: str
    statement: str
    state: str
    verify_commands: tuple[str, ...]
    blocked: tuple[BlockedEntry, ...]
    # The verify ids, positionally matching `verify_commands`. Added because
    # `amend-verify` asks the agent to cite the id of the verify it is
    # replacing, and until now nothing ever showed it one: run
    # r_f6dca96683df recorded a textbook proof that its verify was
    # unsatisfiable and cited the *item* id, because that was the only
    # identifier it had ever been given. An instruction that asks for
    # something the agent cannot know is the same unreachable-machinery bug
    # one level in.
    verify_ids: tuple[str, ...] = ()
    # An open run's currency is findings, not ticked boxes (SPEC.md §7), and
    # the step prompt never mentioned them. `findings.record_finding` had a
    # table, a renderer and a stall check built on it, and the only caller was
    # the e2e driver: a live open run reported "established: nothing yet"
    # while its agent had written a 240-line FINDINGS.md by hand. `mode` is
    # here so the render can ask for the one thing the run is actually for.
    # Defaults keep every existing construction site valid; a closed run is
    # told nothing about findings, because for it a receipt is the currency.
    mode: str = "closed"
    run_root: str = ""
    # What the previous attempt of this item did, when there was one. `None`
    # on a first attempt, and the render then adds nothing: an item that has
    # never failed must not be told to look for a failure.
    #
    # Here rather than in `carry` because it must not be condensable away
    # (§4's exempt set), and because a retry needs it in PREPARE, where the
    # decision "redo the work or question the check" is actually taken, as
    # well as in EXECUTE. `run_item` read the previous attempt from the very
    # beginning and spent it on one decision, whether to reset the worktree;
    # nothing from a failed attempt ever reached the model. Run
    # r_8d33e3b4185c, item i_c140e5bbe4ac: attempt 0 did correct work and
    # failed a verify that could not pass by construction, `verify.suspect`
    # fired saying so, attempt 1 was told none of it, redid the identical
    # work, failed identically, and the item parked. The correction path
    # (`plimsoll finding` then `amend-verify`) had been reachable and
    # describable for a day and has still never been walked, because nothing
    # ever told an agent there was a reason to walk it.
    prior_attempt: PriorAttempt | None = None
    # ``parts/<item_id>`` for an item running alongside others, ``""`` for a
    # serial item, whose commit takes the whole tree and which may therefore
    # write anywhere in it. Pinned rather than passed as a step argument
    # because the executor seam (SPEC.md §16) carries the payload and nothing
    # else: `LoopExecutor` has no database connection and cannot ask whether
    # an item is parallel. Not rendered into the prompt (the planner already
    # writes the constraint into a parallel item's statement, plan.py): it is
    # here so `_dispatch_tool` can refuse a write the item's commit would
    # silently drop.
    part_scope: str = ""


@dataclass(frozen=True)
class StepPayload:
    """Everything a step's session will ever see, as data.

    ``carry`` is the one step-specific field: repo orientation for PREPARE,
    PREPARE's returned note for EXECUTE, diff stat + verify outcome for
    COMMIT. There is no transcript field on purpose.
    """

    step: str
    pinned: PinnedContext
    carry: str

    def render(self) -> str:
        ids = self.pinned.verify_ids
        verify = "\n".join(
            f"- [{ids[i]}] `{c}`" if i < len(ids) else f"- `{c}`"
            for i, c in enumerate(self.pinned.verify_commands)
        )
        if self.pinned.blocked:
            blocked = "\n".join(
                f"- {b.item_id} [{b.block_kind}]: {b.reason}"
                for b in self.pinned.blocked
            )
        else:
            blocked = "- (none)"
        return (
            f"You are the {self.step} step of an autonomous build harness, "
            "working one checklist item. Do this step's job, then reply with "
            "a short plain-text note for the next step.\n\n"
            "Pinned context:\n"
            f"## Goal\n{self.pinned.goal}\n\n"
            f"## Current item\n{self.pinned.item_id} "
            f"[{self.pinned.state}] — {self.pinned.statement}\n\n"
            f"## Verify\n{verify}\n\n"
            f"{self._prior_attempt_block()}"
            f"## Open blocked items (do not re-attempt)\n{blocked}\n\n"
            f"{self._findings_block()}"
            f"## {self.step} input\n{self.carry}\n"
        )

    def _prior_attempt_block(self) -> str:
        """What the last attempt of this item did, for the attempt repeating it.

        Empty on a first attempt (``prior_attempt is None``) and empty for
        COMMIT. COMMIT has no tools, runs only after the verify has passed,
        and summarizes work that is about to be committed: a failure it can
        neither act on nor undo would only invite the commit body to
        editorialise about the item's history, and every line here is
        re-billed per step (§4). PREPARE and EXECUTE are where the choice
        between "redo the work" and "the check is wrong" is actually made, so
        they are the two that get it.

        The failing verify is named by id as well as by command, so it lines
        up with the ids in ``## Verify`` above and can be pasted straight into
        ``amend-verify``. The output is fenced with a fence longer than any
        backtick run inside it (``findings.fence_for``), for the reason
        finding evidence is: recorded output must not be able to forge the
        structure of the document that reports it.
        """
        prior = self.pinned.prior_attempt
        if prior is None or self.step == "COMMIT":
            return ""
        if prior.kind == "interrupted":
            # SPEC.md §4, 1b-8: transport exhaustion abandons an attempt with
            # release semantics. No verify ran to judgement, so this must not
            # read as a failure. What it must say is the thing `run_item`'s
            # skipped reset creates and nothing else discloses: PREPARE's
            # orientation lists *tracked* files, so work the last attempt
            # wrote and never added is invisible, and an agent that cannot see
            # it will write it again or write over it.
            return (
                "## Previous attempt (interrupted, not failed)\n"
                "The last attempt of this item was abandoned because the "
                "backend transport gave out. Nothing failed and no verify was "
                "run to judgement. The worktree was deliberately NOT reset, so "
                "it still holds whatever that attempt had written, including "
                "files that are not tracked yet. Check what is already there "
                "before writing it again.\n\n"
            )
        lines = [
            f"## Previous attempt (this is attempt {prior.attempt_no} of"
            f" {prior.limit})\n"
            "This item has been attempted and failed. Doing the same work "
            "again is the one response already known not to work, so read what"
            " that attempt got before choosing what to do."
        ]
        if prior.verify_id:
            lines.append(
                f"- failed verify: [{prior.verify_id}] `{prior.command}`, exit"
                f" {prior.exit_code}"
            )
        lines.append(f"- recorded as: {prior.error}")
        if prior.output:
            lines.append(f"- what that verify printed{self._output_note(prior)}:")
            fence = fence_for(prior.output)
            lines += [fence, prior.output.rstrip("\n"), fence]
        if prior.suspect:
            # The harness's own sentence, not a paraphrase: `record_failure`
            # emits this same string as `verify.suspect` when the item parks,
            # and two copies of a judgement drift.
            lines.append(f"- the harness's own read: {prior.suspect}")
        return "\n".join(lines) + "\n\n" + self._correction_block(prior)

    @staticmethod
    def _output_note(prior: PriorAttempt) -> str:
        """How much of the output was cut, said rather than left to be inferred.

        Two clips can stack: the receipt keeps the last
        ``receipts.OUTPUT_TAIL_CHARS`` of the real stream, and this prompt
        keeps the last ``RETRY_OUTPUT_CHARS`` of that. Both are disclosed,
        because a tail that reads like a whole output is the failure mode
        ``receipts.output_tail`` returns its `truncated` flag to prevent, and
        an agent that thinks it has seen the start of a build log will draw
        conclusions from a beginning that is not there.
        """
        shown = len(prior.output)
        parts = []
        if shown < prior.output_chars:
            parts.append(
                f"last {shown} of {prior.output_chars} recorded characters"
            )
        if prior.output_truncated:
            parts.append(
                f"the record is itself the last {receipts.OUTPUT_TAIL_CHARS}"
                " characters of a longer stream"
            )
        return f" ({'; '.join(parts)})" if parts else ""

    def _correction_block(self, prior: PriorAttempt) -> str:
        """The `finding` → `amend-verify` path, with the failing id filled in.

        Rendered whenever a retry follows a *verify* failure, not only when
        ``queue.verify_looks_suspect`` has fired. That gate was the obvious
        one and it is wrong: the heuristic needs two recorded failures with
        identical text, and ``record_failure`` parks the item at the second
        one, so under the default limit of 2 it cannot be true at the top of
        any retry. Gating on it would have built the door, described the door,
        and put it behind a condition that never holds at the moment it could
        be used. That is `fb2c9f7`'s bug (verify ids the prompt asked for
        and never showed) one level further in. The suspect sentence, when it
        does fire, is rendered above this as an escalation rather than as the
        key to it.

        ``_amend_block`` says the same thing at length, but only on an open
        run, because it hangs off ``_findings_block``. The July 33-against-29
        incident was a *closed* run, and `5be7909` made findings recordable on
        closed runs precisely so this path could be walked on a frozen
        checklist, which is the only kind of run that section is about. So
        this is the short form, both modes, and only on a retry: the audience
        for it is an agent that has already watched a verify refuse its work,
        and nobody else pays for it.

        Framed as the narrow exception it is, in `_amend_block`'s own terms.
        The temptation this must not create is an agent that reads a hard
        verify as a wrong one.
        """
        if not prior.verify_id:
            return ""
        root = self.pinned.run_root or "<run root>"
        return (
            "Almost always a failing verify means the work is not finished, and"
            " fixing the work is the job. Occasionally the verify is itself "
            "wrong: it asserts a hand-computed constant, or assumes a shape the"
            " world does not have, so no correct work can satisfy it. If you "
            "establish that, correct it rather than giving up or weakening it:\n"
            f"  1. plimsoll finding {root} --established --claim '<why "
            f"{prior.verify_id} cannot be satisfied>' --evidence '<the output "
            "above>' --obtained-by '<how you ran it>'. The claim or evidence "
            f"MUST contain {prior.verify_id}.\n"
            f"  2. plimsoll amend-verify {root} --verify {prior.verify_id} "
            "--command '<the corrected check>' --justified-by <the f_... id "
            "from step 1> --negative-control '<a command proving the "
            "replacement can fail>'. The control is run here and the "
            "amendment is refused unless it exits non-zero.\n"
            "The replacement must test the same thing the original meant to "
            "test. A weaker check that passes is worse than a blocked item, "
            "because it reports success.\n\n"
        )

    def _findings_block(self) -> str:
        """The open-run instruction: how to record what was learned.

        Written into the prompt rather than offered as a tool definition
        because the delegate executor owns its own tool loop and cannot be
        handed one; a shell command is the single channel both executors
        reach. Empty on a closed run, where the receipt is the record and a
        finding would be a second, weaker one.
        """
        if self.pinned.mode != "open":
            return ""
        root = self.pinned.run_root or "<run root>"
        return (
            "## Recording what you learn (this is an OPEN run)\n"
            "This run is judged on findings, not on ticked boxes. A result "
            "that stays in a file you wrote is invisible to the harness: the "
            "progress report and the stall detector both read recorded "
            "findings and nothing else, so an unrecorded result reads as no "
            "progress at all.\n"
            "When you settle something, record it before finishing the step:\n"
            f"  plimsoll finding {root} --established --claim '<what is now "
            "known>' --evidence '<the output or artefact that carries it>' "
            "--obtained-by '<the command or method that produced it>'\n"
            "When you close off a route, record that too. A ruled-out claim "
            "is a real result and stops the ground being covered twice:\n"
            f"  plimsoll finding {root} --ruled-out --claim '<what is not so>' "
            "--evidence '<what showed it>' --obtained-by '<how>' "
            "--obstruction '<what blocks this route>'\n"
            "Record each finding once, as you establish it, not in a batch at "
            "the end.\n"
            "If something you already recorded turns out to be wrong, do not "
            "just record the right version: nothing links the two, so both "
            "read as current and the report contradicts itself. Record the "
            "correction against the id the earlier call printed:\n"
            f"  plimsoll finding {root} --established --claim '<the corrected "
            "claim>' --evidence '<...>' --obtained-by '<...>' --supersedes "
            "<the f_... id of the finding this replaces>\n"
            "The superseded finding is kept, not deleted. Being wrong and "
            "catching it is a result; leaving both versions standing is not.\n"
            "Evidence may span multiple lines — paste real output rather than "
            "summarising it. It is stored verbatim and rendered inside a code "
            "block, so it cannot disturb the structure of FINDINGS.md. The "
            "claim must be a single line.\n\n"
            f"{self._amend_block()}"
        )

    def _amend_block(self) -> str:
        """The one thing an agent may change about its own instructions.

        Written into the prompt because a correction path nothing knows about
        is the same as no correction path. A previous run wrote a verify whose
        premise was false, *recorded a finding proving it false*, and then
        failed against it twice and took the whole run down, because knowing a
        rule is wrong and being allowed to change it are different things.

        Deliberately framed as the narrow, expensive exception it is. The
        temptation this must not create is an agent that treats a hard verify
        as a wrong one.
        """
        if not self.pinned.verify_commands:
            return ""
        root = self.pinned.run_root or "<run root>"
        return (
            "## If a verify is wrong (rare, and evidence-gated)\n"
            "Your verify commands are frozen and they decide whether this item "
            "is done. Normally a failing verify means the work is not finished "
            "and you should fix the work.\n"
            "Occasionally a verify is itself wrong: it asserts a hand-computed "
            "constant, or assumes a shape the world does not have, so no "
            "correct work can ever satisfy it. That is not a reason to give "
            "up, and it is not a reason to weaken the check. Establish it, "
            "then correct it:\n"
            f"  1. plimsoll finding {root} --established --claim '<why this "
            "verify cannot be satisfied>' --evidence '<the output that shows "
            "it>' --obtained-by '<how you ran it>' — the claim or evidence "
            "MUST contain the verify's v_... id.\n"
            f"  2. plimsoll amend-verify {root} --verify <v_...> --command "
            "'<the corrected check>' --justified-by <the f_... id from step 1> "
            "--negative-control '<a command proving the replacement can fail>'."
            " The control is not optional: it is run at amendment time and the"
            " amendment is refused unless it exits non-zero, so a replacement"
            " that cannot fail cannot be installed.\n"
            "The replacement must test the same thing the original meant to "
            "test. A weaker check that passes is worse than a blocked item, "
            "because it reports success. The superseded verify is kept, and "
            "the finding you cited travels with it permanently.\n\n"
        )


def assemble_payload(step: str, pinned: PinnedContext, carry: str = "") -> StepPayload:
    """The one payload constructor — a step cannot receive what this omits."""
    if step not in STEPS:
        raise UnknownStep(f"step must be one of {STEPS}, got {step!r}")
    return StepPayload(step=step, pinned=pinned, carry=carry)


# --- tools ------------------------------------------------------------------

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
}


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
    if call.name == "read_file":
        # SPEC.md §8: the secret must be unreachable, not merely unread. The
        # shell door is masked by a bind mount (safety.sandboxed_argv); this
        # door reads in the harness process, where no mount reaches, so it
        # refuses instead. Both doors read safety.MASKED_FILENAMES, and the
        # refusal is never gated on sandbox_available() — the shell path
        # degrades to an unsandboxed shell on a kernel without user
        # namespaces, and inheriting that degradation would reopen the hole.
        # The refusal is returned, not raised: the step should see why it was
        # turned away and carry on, where an empty read would be
        # indistinguishable from an empty file (DIVERGENCES.md D11).
        if safety.is_masked_path(root, rel):
            return (
                f"refused: {rel!r} is a masked secret (SPEC.md §8) — the harness"
                " makes it unreadable to shell commands and this tool will not"
                " read it either. Continue without its contents."
            )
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


# --- step runner ------------------------------------------------------------


@dataclass(frozen=True)
class LadderRecord:
    """One §4 ladder action above rung 1, recorded per SCHEMA.md §3.

    Field names are ``transport.retry``'s own — ``run_item`` emits one event
    per record verbatim. Rung 1 stays a bare count (``transport_retries``):
    its backoffs never change what the model sees, while every record here
    marks a send whose history, credential or model was altered — the
    "cheaper model silently finishing the run" class the SPEC insists is
    recorded, not inferred.
    """

    condition: str
    action: str
    model_before: str
    model_after: str


@dataclass(frozen=True)
class StepResult:
    text: str
    tool_calls: int  # calls charged to the cap — garbage counts too (#14)
    requeries: int  # garbage calls and empty replies fed back as errors
    transport_retries: int  # backoffs survived — never item attempts (§4)
    usages: tuple[Usage, ...]
    ladder: tuple[LadderRecord, ...] = ()  # rungs 2–4 taken (1b-14)


# The user-role splice that stands in for a condensed span. A marker, not a
# summary: the condenser that could summarize needs the very call that just
# overflowed, so keep-recent is the only honest mechanical condense (§4).
_CONDENSE_MARKER = (
    "[context condensed after overflow: {dropped} earlier message(s) dropped;"
    " the step payload above and the most recent messages are intact]"
)


def _condense_messages(
    messages: list[dict[str, Any]], *, keep_recent: int = bounds.CONDENSE_KEEP_RECENT
) -> tuple[list[dict[str, Any]], int]:
    """Keep-recent condense preserving §4's pinned set; returns (new, dropped).

    ``messages[0]`` is the rendered step payload — the pinned set travels
    inside it, so preserving that one message preserves the exemption. The
    tail keeps the last ``keep_recent`` messages, extended backwards past any
    leading ``tool`` results so no kept result orphans its dropped
    ``tool_calls`` message. Dropping nothing returns the list unchanged with
    ``dropped == 0`` — the caller must treat that as "condensing cannot help".
    """
    cut = len(messages) - keep_recent
    while cut > 1 and messages[cut]["role"] == "tool":
        cut -= 1
    if cut <= 1:
        return messages, 0
    dropped = cut - 1
    marker = {"role": "user", "content": _CONDENSE_MARKER.format(dropped=dropped)}
    return [messages[0], marker, *messages[cut:]], dropped


def _send_on_ladder(
    turn: Turn,
    *,
    max_retries: int,
    sleep: Callable[[float], None],
    rotate: Callable[[], Backend | None] | None = None,
    fallback: Callable[[], tuple[Backend, str] | None] | None = None,
) -> tuple[Any, int, tuple[LadderRecord, ...]]:
    """``turn.send()`` surviving SPEC.md §4's response ladder, cheapest rung first.

    Returns ``(response, rung1_retries, ladder_records)``. Per rung:

    - transient / rate limit → bounded backoff (unchanged 1a behaviour); past
      ``max_retries`` the error re-raises — the caller's problem, but never
      an item attempt.
    - context overflow → condense the history once (pinned payload and recent
      tail kept) and retry; a second overflow, or one that condensing cannot
      shrink, propagates — deterministic failures must not loop.
    - auth failure → ``rotate()`` for the next credential's backend and retry;
      ``None`` (or no rotator) propagates for ``run_item`` to park the item.
    - any other error is a hard failure: with no ``fallback`` it propagates
      exactly as before this ladder existed; with one, the same model is
      retried once — "repeated" — and the second failure swaps in the
      fallback's (backend, model) and retries, recorded. A hard failure on
      the fallback itself propagates: the ladder has no further rung.

    Rungs 2–4 retry without sleeping: their conditions are deterministic, so
    the retry is justified by the changed state (condensed history, new
    credential, new model), never by waiting.
    """
    retries = 0
    records: list[LadderRecord] = []
    condensed = False
    hard_failures = 0
    fell_back = False
    while True:
        try:
            return turn.send(), retries, tuple(records)
        except TransientBackendError:
            if retries >= max_retries:
                raise
            sleep(min(2.0**retries, 30.0))
            retries += 1
        except ContextOverflow:
            if condensed:
                raise
            turn.messages, dropped = _condense_messages(turn.messages)
            if dropped == 0:
                raise
            condensed = True
            records.append(
                LadderRecord(
                    condition="context overflow",
                    action=f"condensed history ({dropped} message(s) dropped),"
                    " retrying once",
                    model_before=turn.model,
                    model_after=turn.model,
                )
            )
        except AuthFailure:
            replacement = rotate() if rotate is not None else None
            if replacement is None:
                raise
            turn.backend = replacement
            records.append(
                LadderRecord(
                    condition="auth failure",
                    action="rotated credential, retrying",
                    model_before=turn.model,
                    model_after=turn.model,
                )
            )
        except Exception as exc:
            if fallback is None or fell_back:
                raise
            hard_failures += 1
            if hard_failures < bounds.HARD_FAILURES_BEFORE_FALLBACK:
                continue  # one same-model retry first — then it is "repeated"
            swapped = fallback()
            if swapped is None:
                raise
            backend, model = swapped
            records.append(
                LadderRecord(
                    condition="repeated hard failure",
                    action=f"failover: fell back after {exc!r}",
                    model_before=turn.model,
                    model_after=model,
                )
            )
            turn.backend = backend
            turn.model = model
            fell_back = True


def _refuse_calls(turn: Turn, calls: tuple[ToolCall, ...], message: str) -> None:
    """Give undispatched calls an error result so the history stays well-formed."""
    for call in calls:
        turn.add_tool_result(call.id, message)


def _extracts_nothing(response: Any) -> bool:
    """SPEC.md §3 (1b-9): a reply the loop can do nothing with.

    Two faces of the same failure: a ``tool_calls`` finish carrying no calls
    would re-send with nothing appended — a silent burn loop — and a blank
    terminal reply would present as a completed step, which is Aider's empty
    patch wearing this loop's modality.
    """
    if response.finish_reason == "tool_calls":
        return not response.tool_calls
    return not (response.text or "").strip() and not response.tool_calls


def run_step(
    payload: StepPayload,
    backend: Backend,
    root: Path,
    *,
    model: str,
    max_tool_calls: int = bounds.MAX_TOOL_CALLS_PER_STEP,
    max_requeries: int = bounds.MAX_REQUERIES_PER_STEP,
    max_transport_retries: int = bounds.MAX_TRANSPORT_RETRIES,
    sleep: Callable[[float], None] = time.sleep,
    rotate: Callable[[], Backend | None] | None = None,
    fallback: Callable[[], tuple[Backend, str] | None] | None = None,
) -> StepResult:
    """One fresh session: payload in, final text out, bounds enforced (#14).

    The ``Turn`` is constructed here and never escapes, so nothing a step
    reads can outlive it. Tool availability comes from the step name alone.

    Two per-step bounds share one exit: on the 26th tool call, or the garbage
    call after the 3rd requery, the step **autosubmits** — undispatched calls
    get error results, the model is told the budget is gone and asked for its
    final note without tools, and that reply's text is returned regardless of
    its finish_reason. A step ends with an answer, never a crash, because
    "the model produced garbage" must not present as "the task failed".

    One exception to that rule (SPEC.md §3, 1b-9): a reply with zero
    extractable actions — a ``tool_calls`` finish with no calls, or a blank
    terminal reply — is requeried once naming the expected form (a one-shot
    flag gates this, though the requery still counts toward ``requeries``);
    a second empty raises ``EmptyExtraction`` carrying the truncated raw
    response, for the caller to record. Silence must never present as a
    completed step. Autosubmit's final reply is exempt: it is terminal by
    design — a budget-exhausted last word, not an extraction.
    """
    tools = STEP_TOOLS[payload.step]
    allowed = frozenset(tool["name"] for tool in tools)
    turn = Turn(backend=backend, model=model, tools=list(tools) or None)
    turn.add_user(payload.render())
    tool_calls = requeries = transport_retries = 0
    ladder: list[LadderRecord] = []

    def send() -> Any:
        nonlocal transport_retries
        response, retries, records = _send_on_ladder(
            turn,
            max_retries=max_transport_retries,
            sleep=sleep,
            rotate=rotate,
            fallback=fallback,
        )
        transport_retries += retries
        ladder.extend(records)
        return response

    def finish(response: Any) -> StepResult:
        return StepResult(
            text=response.text,
            tool_calls=tool_calls,
            requeries=requeries,
            transport_retries=transport_retries,
            usages=tuple(turn.usages),
            ladder=tuple(ladder),
        )

    def autosubmit(reason: str) -> StepResult:
        turn.add_user(
            f"{reason}. No further tool calls will be dispatched. Reply now "
            "with your final plain-text note for the next step."
        )
        return finish(send())

    response = send()
    empty_requeried = False
    while True:
        if _extracts_nothing(response):
            if empty_requeried:
                raise EmptyExtraction(repr(response)[:500])
            empty_requeried = True
            requeries += 1
            turn.add_user(
                "error: your reply contained no extractable action — no tool"
                " calls and no text. Reply either with well-formed tool calls"
                " or with a non-empty plain-text note for the next step."
            )
            response = send()
            continue
        if response.finish_reason != "tool_calls":
            return finish(response)
        calls = response.tool_calls
        for index, call in enumerate(calls):
            if tool_calls >= max_tool_calls:
                _refuse_calls(
                    turn, calls[index:], "error: the step's tool budget is exhausted"
                )
                return autosubmit(
                    f"This step's tool budget ({max_tool_calls} calls) is exhausted"
                )
            tool_calls += 1
            try:
                result = _dispatch_tool(
                    Path(root),
                    allowed,
                    call,
                    write_scope=payload.pinned.part_scope or None,
                )
            except (UnknownTool, KeyError, TypeError) as exc:
                # Model garbage — unknown/disallowed tool or malformed
                # arguments. PathEscapesRoot is deliberately NOT here.
                garbage = f"error: bad tool call {call.name!r}: {exc!r}"
                if requeries >= max_requeries:
                    _refuse_calls(turn, calls[index:], garbage)
                    return autosubmit(
                        f"The requery limit ({max_requeries}) is exhausted"
                    )
                requeries += 1
                result = f"{garbage}; fix the call and retry"
            turn.add_tool_result(call.id, result)
        response = send()


# --- git mechanics ----------------------------------------------------------


# SPEC.md §9: agent commits are made as ``plimsoll <noreply>`` and never
# signed — a signature would misattribute agent output to the keyholder. The
# env overrides beat any repo/global user.* config; --no-gpg-sign beats any
# commit.gpgsign=true the operator has set. Hooks are disabled outright:
# ``.git/hooks`` is agent-writable, so a hook would be agent code running in
# the harness environment — outside the safety envelope — and a broken one
# would crash the mechanical commit besides.
HARNESS_AUTHOR_NAME = "plimsoll"
HARNESS_AUTHOR_EMAIL = "noreply"
_COMMIT_ENV = {
    "GIT_AUTHOR_NAME": HARNESS_AUTHOR_NAME,
    "GIT_AUTHOR_EMAIL": HARNESS_AUTHOR_EMAIL,
    "GIT_COMMITTER_NAME": HARNESS_AUTHOR_NAME,
    "GIT_COMMITTER_EMAIL": HARNESS_AUTHOR_EMAIL,
}


def _git(root: Path, *args: str, env: dict[str, str] | None = None) -> str:
    proc = subprocess.run(
        ["git", "-C", str(root), "-c", "core.hooksPath=/dev/null", *args],
        capture_output=True,
        text=True,
        check=True,
        env=safety.agent_env({**os.environ, **(env or {})}),
    )
    return proc.stdout


def reset_worktree(root: Path) -> None:
    """Discard a prior attempt's half-work before retrying (SPEC.md §3).

    "The worktree is reset to the last item commit before it is retried, since
    a half-finished item's tree is not a state the loop reasoned about" — that
    covers every retry, reclaimed or plainly failed: a failed attempt's debris
    could even make the retry's verify pass spuriously.

    The one exception (§4, 1b-8): a transport-exhausted abandon. There the
    tree IS a state the loop reasoned about — the model's own written work,
    interrupted by weather — and ``run_item`` skips this reset to resume it.
    """
    root = Path(root)
    _git(root, "reset", "--hard")
    _git(root, "clean", "-fd")


@dataclass(frozen=True)
class CommitInfo:
    sha: str
    files: int
    insertions: int
    deletions: int


def _numstat_totals(numstat: str) -> tuple[int, int, int]:
    files = insertions = deletions = 0
    for line in numstat.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        files += 1
        added, deleted = parts[0], parts[1]
        insertions += int(added) if added.isdigit() else 0  # '-' for binary
        deletions += int(deleted) if deleted.isdigit() else 0
    return files, insertions, deletions


def _diff_vs_head(root: Path, scope: str | None) -> tuple[str, tuple[str, ...]]:
    """``(numstat, names)`` for ``scope`` against HEAD, in a throwaway index.

    A throwaway index (GIT_INDEX_FILE), seeded from HEAD, exactly as
    `receipts.worktree_sha` does. Staging into the *real* index was the
    subtler half of the parallel-commit bug: `git commit` commits the whole
    index, so between the stat and `commit_item` a sibling could commit our
    staged files, and the item's own commit then came out empty. Nothing
    shared is touched, so this needs no lock and cannot lose a race, which is
    also what lets `out_of_part_changes` run a whole-tree `add` beside a
    sibling's scoped one.
    """
    root = Path(root)
    with tempfile.TemporaryDirectory(prefix="pl-stat-") as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
        # Seed from HEAD so the diff is against the last commit rather than
        # against nothing. A repo with no commits yet (the first item of a
        # fresh run) has no HEAD to read, and an empty index is then already
        # the right starting point.
        if subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", "-q", "HEAD"],
            capture_output=True,
            env=safety.agent_env(dict(os.environ)),
        ).returncode == 0:
            _git(root, "read-tree", "HEAD", env=env)
        _git(root, "add", "-A" if scope is None else scope, env=env)
        numstat = _git(root, "diff", "--cached", "--numstat", env=env)
        # The name-list comes from the same private index: the scope diff
        # (1b-4) used to read it off the real one, which is now empty here.
        # -z: raw NUL-separated names, so core.quotepath never octal-escapes a
        # non-ASCII path into a spurious out-of-scope match.
        paths = tuple(
            path
            for path in _git(
                root, "diff", "--cached", "--name-only", "-z", env=env
            ).split("\0")
            if path
        )
    return numstat, paths


def stage_all(
    root: Path, scope: str | None = None
) -> tuple[int, int, int, tuple[str, ...]]:
    """Stage, and return the staged (files, insertions, deletions).

    This runs before COMMIT so the step can be told what it is committing, and
    it stages into the *real* index — which makes it the second whole-tree
    operation, easy to miss because it only reads a diff stat.

    Scoped and locked for the same reason `commit_item` is. `git commit`
    commits the whole index, so a sibling's `git add -A` here lands its files
    in the next item's commit. Caught by
    `tests/test_parallel_items.py::test_each_item_committed_only_its_own_work`,
    which found one item's commit carrying another's file while `commit_item`
    alone was scoped.
    """
    numstat, paths = _diff_vs_head(Path(root), scope)
    files, insertions, deletions = _numstat_totals(numstat)
    return files, insertions, deletions, paths


def out_of_part_changes(root: Path) -> tuple[str, ...]:
    """What a parallel item wrote that its own scoped commit will not take.

    The mirror image of `stage_all`'s scope, and the blind spot it created:
    scoping the stage to ``parts/<item_id>`` means a write anywhere else never
    reaches the staged name-list, so it is not committed, not reported by the
    1b-4 scope diff (which reads that list), and deleted by the next
    `reset_worktree`. Work that was done, paid for and destroyed, with no
    event, file or line of report that it had existed.

    Read from the whole tree rather than from what the item is known to have
    written, because on the delegate path (SPEC.md §16) that is unknowable:
    ``claude -p`` owns its tool loop and the harness never sees a write until
    it is on disk. `isolation.part_escapes` then drops what belongs to some
    item (anything under ``parts/``) and what the harness itself wrote
    (``isolation.HARNESS_DOCUMENTS``), leaving the paths no commit will claim.
    """
    _, paths = _diff_vs_head(Path(root), None)
    return isolation.part_escapes(paths)


def commit_item(
    root: Path,
    item_id: str,
    statement: str,
    *,
    body: str = "",
    scope: str | None = None,
) -> CommitInfo:
    """The mechanical commit: subject cites the item id, never model-chosen.

    ``--allow-empty`` keeps the one-item-one-commit invariant even when a
    verify passed without a diff — resume-from-last-commit (PLAN.md §5 item 7)
    needs the commit to exist. Author and committer are pinned to the harness
    identity and signing is forced off, regardless of operator git config.
    """
    root = Path(root)
    message = f"{item_id}: {statement}"
    if body:
        message += f"\n\n{body}"
    # `scope` stages one directory instead of the whole tree, so a parallel
    # item cannot sweep a sibling's half-finished work into its own commit.
    # The lock is held across add+commit+rev-parse: git's index is one file
    # with its own lock, and HEAD read after another thread committed would
    # attribute that thread's sha to this item.
    with isolation.COMMIT_LOCK:
        _git(root, "add", "-A" if scope is None else scope)
        _git(
            root, "commit", "--allow-empty", "--no-gpg-sign", "-m", message,
            env=_COMMIT_ENV,
        )
        sha = _git(root, "rev-parse", "HEAD").strip()
        numstat = _git(
            root, "diff-tree", "--no-commit-id", "--numstat", "--root", "-r", "HEAD"
        )
    files, insertions, deletions = _numstat_totals(numstat)
    return CommitInfo(sha=sha, files=files, insertions=insertions, deletions=deletions)


# --- verify -----------------------------------------------------------------


def _text(chunk: str | bytes | None) -> str:
    """TimeoutExpired may carry None or bytes even under ``text=True``."""
    if chunk is None:
        return ""
    if isinstance(chunk, bytes):
        return chunk.decode("utf-8", errors="replace")
    return chunk


def _run_shell(command: str, root: Path, timeout_s: int) -> tuple[int, str]:
    """One shell command → (exit_code, combined output); a hang is exit 124.

    The ``timeout(1)`` convention, never an exception: a hung verify on an
    unattended run must fail the attempt, not crash the loop with the item
    stranded in ``verifying``.

    Safety envelope (core-plan #18): when the kernel allows it the command
    runs inside the userns sandbox with ``.env`` masked; otherwise it
    degrades to a plain shell — a hardened kernel must not brick the loop.
    Either way the environment is ``agent_env()``, so ``SSH_AUTH_SOCK``
    never reaches an agent-side command.
    """
    argv: str | list[str]
    if safety.sandbox_available():
        argv, use_shell = safety.sandboxed_argv(command, root), False
    else:
        argv, use_shell = command, True
    try:
        proc = subprocess.run(
            argv,
            shell=use_shell,
            cwd=root,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            env=safety.agent_env(),
        )
        return proc.returncode, _text(proc.stdout) + _text(proc.stderr)
    except subprocess.TimeoutExpired as exc:
        return 124, _text(exc.stdout) + _text(exc.stderr)


def run_verify(
    conn: sqlite3.Connection,
    path: str | Path,
    run_id: str,
    item_id: str,
    attempt_id: str,
    root: Path,
    *,
    now: int,
    item_scope: Path | None = None,
) -> tuple[str, int]:
    """Run the item's verify commands in order; stop at the first non-zero.

    Every completed execution — pass, fail, or exit 2 — writes a receipt
    (SCHEMA.md §1: command as executed, exit, duration, output hash, the
    worktree SHA it ran against, assertion count, control exit) and emits
    ``verify.ran`` (SCHEMA.md §3). The negative control runs only after an
    exit 0, the one case where its result gates a tick; its own hang is
    exit 124, which counts as "proved it can fail".
    Returns (command, exit_code) for the last command run.
    """
    rows = conn.execute(
        "SELECT id, command, timeout_s, negative_control, assertion_regex"
        " FROM verify_cmd WHERE item_id = ?"
        f" AND {LIVE_VERIFY_SQL} ORDER BY rowid",
        (item_id, item_id),
    ).fetchall()
    command, exit_code = "", 0
    for vid, command, timeout_s, control, assertion_regex in rows:
        started = time.monotonic()
        exit_code, output = _run_shell(command, root, timeout_s)
        duration_ms = int((time.monotonic() - started) * 1000)
        tree_sha = receipts.worktree_sha(root, item_scope)
        assertion_count = receipts.parse_assertion_count(output, assertion_regex)
        control_exit = None
        if exit_code == 0 and control is not None:
            control_exit, _ = _run_shell(control, root, timeout_s)
        receipts.write_receipt(
            conn,
            path,
            run_id,
            item_id=item_id,
            verify_cmd_id=vid,
            attempt_id=attempt_id,
            command=command,
            exit_code=exit_code,
            duration_ms=duration_ms,
            output_sha256=hashlib.sha256(output.encode("utf-8")).hexdigest(),
            tree_sha=tree_sha,
            assertion_count=assertion_count,
            negative_control_exit=control_exit,
            ran_at=now,
            # The output itself, not only its fingerprint. `output_sha256`
            # still covers the whole stream; this is the part a human reads.
            output=output,
        )
        append_event(
            conn,
            path,
            run_id,
            "verify.ran",
            item_id=item_id,
            data={
                "command": command,
                "exit_code": exit_code,
                "assertion_count": assertion_count,
                "tree_sha": tree_sha,
            },
        )
        if exit_code != 0:
            break
    return command, exit_code


# --- the per-item loop ------------------------------------------------------


def _attempt_cost(usages: list[Usage]) -> float | None:
    """Attempt-level ``cost_usd``: sum of the metered usages, or ``None``.

    ``None`` when *no* usage carries a cost — the CLI/subscription path,
    where the attempt row stays NULL per SCHEMA.md. When priced and unpriced
    usages mix (a rung-4 fallback crossing models), the sum of the known
    costs is a floor on real spend, and a floor must still reach the cost
    cap — so partial knowledge sums rather than degrading to NULL (1b-15).
    """
    metered = [u.cost_usd for u in usages if u.cost_usd is not None]
    if not metered:
        return None
    return sum(metered)


def _served_model(usages: list[Usage]) -> str | None:
    """What actually answered, as opposed to what was asked for.

    ``attempt.model`` is written at attempt start from the configured value,
    before any call happens, so on the delegate path it held the CLI alias
    ('opus') and nothing recorded the id that served. A model silently
    resolving elsewhere left no trace, in the column whose whole purpose is
    making runs comparable.

    ``None`` when nothing reported one: an unreported model is not evidence
    that the requested one served, and filling intent in here would erase the
    only signal a substitution could ever produce.

    Where an attempt crossed models (a §4 rung-4 fallback), every distinct id
    is kept, comma separated, rather than one winning. "Which model did this
    attempt use" has more than one true answer there, and picking a favourite
    would hide exactly the event the fallback exists to survive.
    """
    seen = dict.fromkeys(u.model for u in usages if u.model)
    return ", ".join(seen) or None


def _tick(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    attempt_id: str,
    *,
    now: int,
    cost_usd: float | None,
    input_tokens: int,
    output_tokens: int,
    transport_retries: int = 0,
    model_served: str | None = None,
) -> None:
    """The single path from verify-passed to done; runs only behind a gate
    verdict of ``ok`` (core-plan #12)."""
    queue.record_success(
        conn,
        path,
        item_id,
        attempt_id,
        now=now,
        cost_usd=cost_usd,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        transport_retries=transport_retries,
        model_served=model_served,
    )


def _is_transport_abandon(outcome: str, error: str | None) -> bool:
    """SPEC.md §4's one release-semantics abandon, told apart by its prefix.

    Two readers need this and they must never disagree: ``run_item`` skips the
    worktree reset for it (a retry resumes, never restarts), and
    ``_prior_attempt`` must not render it as a failure. SCHEMA.md pins the
    attempt outcomes, so the reason prefix is the entire discriminator between
    a transport abandon and a paused or reclaimed one.
    """
    return outcome == "abandoned" and (error or "").startswith(TRANSPORT_EXHAUSTED)


def _prior_attempt(conn: sqlite3.Connection, item_id: str) -> PriorAttempt | None:
    """The last ended attempt, as much of it as the retry needs to be told.

    Reads the failing verify's output out of the ``receipt`` row for that
    attempt. It is there for every completed execution, pass or fail:
    ``run_verify`` writes the receipt *before* it breaks on a non-zero exit,
    and schema v15 gave the row ``output_tail``/``output_truncated``
    (`240b10a`). Only the ``receipt.written`` *event* is gated on exit 0, which
    is why an event stream shows receipts for the passing verifies of a failed
    item and none for the failing one, and why it looked as though nothing kept
    what a failing verify said. ``blocked._last_failing_output`` has read the
    same rows since v15.

    ``None`` for an attempt that is neither a recorded failure nor a transport
    abandon (a pause, a claim expiry). Nothing failed there and the worktree
    was reset, so the retry is starting from the last commit with nothing to
    be told; saying "attempt 2 of 2" would be wrong besides, since neither
    outcome touches ``consecutive_failures``.
    """
    row = conn.execute(
        "SELECT id, outcome, error FROM attempt WHERE item_id = ? AND ended_at IS NOT NULL"
        " ORDER BY seq DESC LIMIT 1",
        (item_id,),
    ).fetchone()
    if row is None:
        return None
    attempt_id, outcome, error = row
    if _is_transport_abandon(outcome, error):
        return PriorAttempt(kind="interrupted")
    if outcome != "failed":
        return None
    failures, max_retries = conn.execute(
        "SELECT consecutive_failures, max_retries FROM item WHERE id = ?",
        (item_id,),
    ).fetchone()
    # `consecutive_failures` is what the breaker counts and what
    # `effective_max_retries` is compared against, so the attempt number is
    # derived from the same pair `record_failure` will judge this attempt on.
    receipt = conn.execute(
        "SELECT verify_cmd_id, command, exit_code, output_tail, output_truncated"
        " FROM receipt WHERE attempt_id = ? AND exit_code <> 0"
        " ORDER BY ran_at DESC, rowid DESC LIMIT 1",
        (attempt_id,),
    ).fetchone()
    if receipt is None:
        # A failure with no failing receipt: an empty extraction, a doc-audit
        # miss, a refused tick. The recorded error is then the whole of what
        # is known, and there is no verify to name or to offer to amend.
        return PriorAttempt(
            kind="failed",
            attempt_no=failures + 1,
            limit=queue.effective_max_retries(max_retries),
            error=error or "",
        )
    verify_cmd_id, command, exit_code, output_tail, output_truncated = receipt
    recorded = output_tail or ""
    shown, _ = receipts.output_tail(recorded, RETRY_OUTPUT_CHARS)
    return PriorAttempt(
        kind="failed",
        attempt_no=failures + 1,
        limit=queue.effective_max_retries(max_retries),
        error=error or "",
        verify_id=verify_cmd_id,
        command=command,
        exit_code=exit_code,
        output=shown,
        output_chars=len(recorded),
        output_truncated=bool(output_truncated),
        suspect=queue.verify_looks_suspect(conn, item_id),
    )


def _pinned(
    conn: sqlite3.Connection,
    run_id: str,
    item_id: str,
    root: Path | None = None,
    prior_attempt: PriorAttempt | None = None,
) -> PinnedContext:
    goal, statement, state, mode = conn.execute(
        "SELECT r.goal, i.statement, i.state, r.mode FROM item i"
        " JOIN run r ON r.id = i.run_id WHERE i.id = ?",
        (item_id,),
    ).fetchone()
    # rowid order is load_checklist's insertion order; verify_cmd ids are
    # hashes, so ORDER BY id would scramble the authored sequence.
    verify_rows = conn.execute(
        "SELECT id, command FROM verify_cmd WHERE item_id = ?"
        f" AND {LIVE_VERIFY_SQL} ORDER BY rowid",
        (item_id, item_id),
    ).fetchall()
    commands = tuple(command for _, command in verify_rows)
    verify_ids = tuple(vid for vid, _ in verify_rows)
    blocked = tuple(
        BlockedEntry(item_id=iid, block_kind=kind, reason=reason or "")
        for iid, kind, reason in conn.execute(
            "SELECT id, block_kind, block_reason FROM item"
            " WHERE run_id = ? AND state = 'blocked' ORDER BY ordinal",
            (run_id,),
        )
    )
    return PinnedContext(
        goal=goal,
        item_id=item_id,
        statement=statement,
        state=state,
        verify_commands=commands,
        verify_ids=verify_ids,
        blocked=blocked,
        mode=mode,
        run_root=str(root) if root is not None else "",
        prior_attempt=prior_attempt,
        # The write door for a parallel item (see `PinnedContext.part_scope`).
        # Read per step rather than passed down from `run_item` so every
        # payload constructed here carries it, including the COMMIT payload,
        # whose step has no tools and for which it is therefore inert.
        part_scope=(
            isolation.part_pathspec(item_id)
            if isolation.is_parallel(conn, item_id)
            else ""
        ),
    )


def _orientation(root: Path) -> str:
    return "Tracked files in the worktree:\n" + _git(root, "ls-files")


def run_item(
    conn: sqlite3.Connection,
    path: str | Path,
    item_id: str,
    backend: Backend,
    root: Path,
    *,
    now: int,
    model: str = "faux-1",
    claim_id: str | None = None,
    control: Callable[[], str | None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    executor: Executor | None = None,
    clock: Callable[[], int] | None = None,
) -> str:
    """Drive one ready item through the three steps; return its final state.

    ``executor`` is the SPEC.md §16 seam: every step runs through it. When
    ``None`` (every 1a caller), a ``LoopExecutor`` over ``backend``/``model``/
    ``sleep`` is built here, which is exactly the pre-seam behaviour.

    ``control``, when given, is polled before each step and before the verify
    (SPEC.md §7): a ``'pause'`` answer abandons the in-flight work — the open
    attempt ends ``outcome='abandoned'`` with its accumulated usage, the claim
    is released ``running`` → ``ready``, and ``'paused'`` is returned. A
    committed item is never lost because pause is not polled after the tick.
    ``'stop'`` is deliberately NOT honored here — stop finishes the current
    item; the run driver acts on it at the item boundary.

    claim → attempt → (worktree reset when any prior attempt ended — a retry
    starts from the last commit, EXCEPT after a transport-exhausted abandon,
    which resumes the written tree per §4) → PREPARE → EXECUTE → verifying → verify
    (receipts written) → gate → tick + mechanical commit; or exit 2 →
    ``record_precondition_unmet``; gate anomaly → ``record_halt``; anything
    else non-zero (or a stale receipt) → ``record_failure``.

    The two of those that SPEC.md §7 names — exit 2, and ``record_failure``
    reaching the §3 ladder's limit — re-render BLOCKED.md through
    ``park_recorded`` before returning, so what an item is owed is legible
    while the run carries on rather than only when the queue runs dry.

    Two run-level bounds (#14): the iteration budget is checked before the
    claim — an exhausted run raises ``bounds.IterationBudgetExhausted`` and
    nothing is claimed or attempted — and the item ceiling is checked after
    every step, aborting the item immediately on a trip (SPEC.md §5: the cap
    "aborts cheaply", never winding down through the remaining steps). The
    ceiling's unit follows ``run.backend``: USD on the metered API, wall-clock
    on a subscription CLI. The abort parks ``blocked(sticky)`` rather than
    ending ``ready`` for a retry: the next attempt would take the same item the
    same way into the same bound, so it is a park for an operator, not a
    failure for the breaker. Each
    transport backoff a step survived is emitted as a ``transport.retry``
    event; the attempt count is untouched by them (§4). Past a step's bounded
    backoff, ``TransientBackendError`` does not escape either: the attempt is
    abandoned with the ``transport exhausted`` reason, the claim released, and
    ``'transport_exhausted'`` returned — never a crash with the claim held,
    and never an item attempt consumed by weather.

    A step that stays empty past its in-step requery (SPEC.md §3, 1b-9)
    surfaces as ``EmptyExtraction`` and is recorded as an ordinary failure —
    ``empty extraction: <raw response>`` in the attempt's error field — riding
    the same breaker as a failed verify: retry from the last commit, then
    ``blocked`` with the mismatch on record.

    ``clock`` (SPEC.md §3, 1b-11) is read once after each step that ran in
    the ``running`` state to refresh the claim's heartbeat — step-boundary
    granularity is the finest the executor seam allows, since a delegate
    step owns its own interior (§16). ``None`` beats with the frozen
    ``now``: correct for closed replays, where nothing is concurrent enough
    to reclaim.
    """
    root = Path(root)
    if executor is None:
        # Imported here, not at module top: executor.py wraps this module's
        # run_step, so a top-level import would be circular.
        from plimsoll.executor import LoopExecutor

        executor = LoopExecutor(backend=backend, model=model, sleep=sleep)
    row = conn.execute(
        "SELECT run_id, statement, state FROM item WHERE id = ?", (item_id,)
    ).fetchone()
    if row is None:
        raise queue.UnknownItem(f"no item {item_id!r}")
    run_id, statement, state = row
    if state != "ready":
        raise NotReady(f"item {item_id!r} is {state!r}; run_item claims from ready")

    bounds.check_iteration_budget(conn, run_id)
    ceiling = bounds.item_ceiling(conn, run_id)

    # `None` for a serial item: the whole worktree, exactly as before. For a
    # parallel item it is the one directory that item may write, and the three
    # whole-tree operations below (retry reset, receipt tree_sha, commit) are
    # scoped to it so concurrent items cannot destroy, expire or steal each
    # other's work.
    item_scope = isolation.scope_of(conn, root, item_id)
    if item_scope is not None:
        isolation.ensure_part_dir(root, item_id)

    prior = conn.execute(
        "SELECT outcome, error FROM attempt WHERE item_id = ? AND ended_at IS NOT NULL"
        " ORDER BY seq DESC LIMIT 1",
        (item_id,),
    ).fetchone()

    cid = claim_id or f"loop-{item_id}"
    beat_now = clock if clock is not None else (lambda: now)
    queue.claim(conn, path, item_id, claim_id=cid, now=now)
    # Live clock, not the frozen ``now``: end_attempt derives wall_ms from
    # ended_at - started_at, so a frozen pair records every attempt as 0ms.
    # The wc2 runs took 26 minutes and recorded none of it (§5 makes
    # wall-clock the ceiling's unit on a subscription backend).
    # The item's wall-clock zero (SPEC.md §5). Read from the same clock the
    # heartbeat uses, so a closed replay (``clock=None``, frozen ``now``)
    # measures an elapsed of 0 and the wall-clock bound cannot fire there:
    # nothing in a replay is actually elapsing.
    item_started = beat_now()
    attempt = queue.start_attempt(
        conn, path, item_id, started_at=item_started, model=model
    )
    if prior is not None:
        # Any ended attempt makes this a retry — reset, reclaimed or failed —
        # EXCEPT a transport-exhausted abandon: §4, a retry resumes, never
        # restarts. The model's written work is the state being resumed;
        # wiping it is NullClaw's bug. Pause and every other abandon still
        # reset — their debris could make the retry's verify pass spuriously.
        outcome, error = prior
        if not _is_transport_abandon(outcome, error):
            # Scoped for a parallel item: `git reset --hard` here would delete
            # a sibling's in-flight work with no record it ever existed.
            if item_scope is None:
                reset_worktree(root)
            else:
                isolation.reset_part(root, item_id)

    def park_recorded(state: str, *, at: float) -> str:
        """Re-render BLOCKED.md whenever a recorder parked this item (D6).

        SPEC.md §7's artifact table makes the harness write BLOCKED.md "on
        exit 2 or attempt exhaustion", and the §3 bounds table ends every
        retry ladder with "2 attempts, then BLOCKED.md". Only the queue's own
        exhaustion ever wrote it, so an item could park on either of the two
        named paths and the file would say nothing until the run ended —
        which on an open run is never. The recorders are the only things that
        know a park happened (``record_failure`` returns ``'blocked'`` only at
        the limit, ``'ready'`` on the way there), so the write hangs off their
        return value rather than off a second reading of the item row.

        Whole-file from the item table, through the one writer the
        queue-exhaustion path already uses: the document is a rendering of
        current state and never an accreted history, so two parks in one run
        leave one file rather than two halves that disagree.

        ``RefusingHumanOverwrite`` is swallowed for the reason
        ``lifecycle._record_exhausted`` swallows it: the park is already
        durable in the item row and the ``blocked.raised`` event, and writing
        a file must never be what stops an item being parked. It is a live
        path, not a defensive one — ``audit._append_blocked`` appends doc-audit
        findings to this same file unstamped, so any audited run reaches here
        with a file this writer is obliged to refuse.
        """
        if state != "blocked":
            return state
        try:
            blocked.write_blocked(
                conn, run_id, root=root, generated_at=blocked.stamp_time(at)
            )
        except RefusingHumanOverwrite:
            pass
        return state

    # Toolchain preflight (SPEC.md §8, 1b-6): a verify naming an absent binary
    # can never pass, so park it exit-2-style now and spend zero executor
    # steps. After the claim because park mechanics need an open attempt;
    # before PREPARE because that is the point.
    verify_commands = [
        c
        for (c,) in conn.execute(
            "SELECT command FROM verify_cmd WHERE item_id = ?"
            f" AND {LIVE_VERIFY_SQL} ORDER BY rowid",
            (item_id, item_id),
        )
    ]
    absent = toolchain.missing_binaries(verify_commands, root)
    if absent:
        queue.start_verifying(
            conn,
            path,
            item_id,
            reason=f"toolchain preflight: missing {', '.join(absent)}",
        )
        return park_recorded(
            queue.record_precondition_unmet(
                conn,
                path,
                item_id,
                attempt,
                now=now,
                command=toolchain.discharge_command(absent),
            ),
            at=now,
        )

    spent = 0.0
    transport = 0
    results: list[StepResult] = []

    def step_done(result: StepResult, *, beat: bool = True) -> None:
        """Fold one step into the item's running spend and transport record.

        ``beat`` refreshes the claim's heartbeat (1b-11): a surviving step is
        this worker's proof of life, so ``reclaim_stale`` on a restarted
        driver never steals a claim that is still being worked. COMMIT sets
        it False — that step runs in ``verifying``, which the reclaim scan
        never touches and ``queue.heartbeat`` rejects.
        """
        nonlocal spent, transport
        if beat:
            queue.heartbeat(conn, item_id, claim_id=cid, now=beat_now())
        results.append(result)
        # None is unmetered: it cannot count toward a dollar cap (consistent
        # with bounds.py's IS NOT NULL sums), so the cap sees the metered
        # floor of real spend, never an invented figure.
        spent += sum(u.cost_usd for u in result.usages if u.cost_usd is not None)
        transport += result.transport_retries
        # 1b-15: a metering backend that missed its price table announces the
        # gap in the event stream — once per distinct model per step — so an
        # unmetered attempt on a metered backend is visible, never a silent
        # zero. The purely unmetered path (CLI/delegate) emits nothing.
        unpriced: dict[str, tuple[int, int]] = {}
        for u in result.usages:
            if u.unpriced_model:
                prompt, completion = unpriced.get(u.model, (0, 0))
                unpriced[u.model] = (
                    prompt + u.prompt_tokens,
                    completion + u.completion_tokens,
                )
        for unpriced_model, (prompt, completion) in unpriced.items():
            append_event(
                conn,
                path,
                run_id,
                "pricing.unknown_model",
                item_id=item_id,
                data={
                    "model": unpriced_model,
                    "prompt_tokens": prompt,
                    "completion_tokens": completion,
                },
            )
        for _ in range(result.transport_retries):
            append_event(
                conn,
                path,
                run_id,
                "transport.retry",
                item_id=item_id,
                data={
                    "condition": "rate limit / transient 5xx",
                    "action": "backed off and retried",
                    "model_before": model,
                    "model_after": model,
                },
            )
        # Rungs 2–4 (1b-14): one event per ladder action, the record's own
        # fields — a fallback that changed the model is visible in the stream,
        # never inferred from confusing output (§4).
        for record in result.ladder:
            append_event(
                conn,
                path,
                run_id,
                "transport.retry",
                item_id=item_id,
                data={
                    "condition": record.condition,
                    "action": record.action,
                    "model_before": record.model_before,
                    "model_after": record.model_after,
                },
            )

    def over_ceiling() -> str | None:
        """The §5 ceiling check, in the unit this run's backend charges in.

        Called after every step: the cap "aborts cheaply", never winding down
        through the remaining, more expensive steps. Elapsed is measured at
        step boundaries only, which is the finest granularity the executor
        seam allows (§16 gives a delegate step its own interior) — and why §5
        makes stall detection, not this, the primary signal on a subscription
        run.
        """
        return ceiling.trip_reason(
            spent_usd=spent, elapsed_s=beat_now() - item_started
        )

    def abort_over_cap(reason: str, *, from_running: bool) -> str:
        """SPEC.md §5: the item cap aborts *that item*, records it, the loop
        continues — and the item parks ``blocked(sticky)``, not ``ready``.

        This used to go through ``record_failure``, which made the abort an
        ordinary retryable failure. In production item #3 of an open delegate
        run therefore aborted on the cost cap, was retried byte-identically,
        and aborted again at the same figure: two attempts and roughly $11 of
        notional spend for nothing. A ceiling trip is not transient. The next
        attempt would run the same item, the same way, into the same bound, so
        retrying is the one response guaranteed not to work — the same
        reasoning #28712 and ``record_halt`` already apply to a lying verify.
        Sticky and immediate: the failure counter is untouched (no attempt is
        consumed on the way to a park that was never going to clear itself),
        and clearing it takes an operator raising the cap or unblocking, both
        of which are decisions the harness does not have the standing to make.
        """
        if from_running:
            queue.start_verifying(conn, path, item_id, reason=reason)
        return queue.record_halt(
            conn,
            path,
            item_id,
            attempt,
            now=beat_now(),
            reason=reason,
            transport_retries=transport,
        )

    def pause_requested() -> bool:
        return control is not None and control() == "pause"

    def pause_item() -> str:
        """SPEC.md §7 pause: abandon the attempt with its usage, release the claim."""
        usages = [u for r in results for u in r.usages]
        queue.release(
            conn,
            path,
            item_id,
            now=beat_now(),
            reason="pause requested",
            cost_usd=_attempt_cost(usages),
            input_tokens=sum(u.prompt_tokens for u in usages),
            output_tokens=sum(u.completion_tokens for u in usages),
            transport_retries=transport,
            model_served=_served_model(usages),
        )
        return "paused"

    def release_exhausted(exc: TransientBackendError) -> str:
        """§4 past the ladder's cheapest rung: the step's bounded backoff is
        spent and the backend is still down. Nothing failed — abandon the
        attempt with the completed steps' usage, release the claim, and leave
        the worktree exactly as the model left it: the transport reason prefix
        tells the retry to skip the reset and resume from the written state."""
        usages = [u for r in results for u in r.usages]
        queue.release(
            conn,
            path,
            item_id,
            now=beat_now(),
            reason=f"{TRANSPORT_EXHAUSTED}: {exc}",
            cost_usd=_attempt_cost(usages),
            input_tokens=sum(u.prompt_tokens for u in usages),
            output_tokens=sum(u.completion_tokens for u in usages),
            transport_retries=transport,
            model_served=_served_model(usages),
        )
        return "transport_exhausted"

    def record_empty(exc: EmptyExtraction, *, from_running: bool) -> str:
        """SPEC.md §3 (1b-9): the step's second modality miss in a row. The
        requery already happened inside the step; recording rides the §3
        breaker — retry from the last commit, then ``blocked`` — with the raw
        response logged in the attempt's error field."""
        if from_running:
            queue.start_verifying(conn, path, item_id, reason="empty extraction")
        at = beat_now()
        return park_recorded(
            queue.record_failure(
                conn,
                path,
                item_id,
                attempt,
                now=at,
                error=f"empty extraction: {exc.raw}",
                transport_retries=transport,
            ),
            at=at,
        )

    def park_auth(exc: AuthFailure, *, from_running: bool) -> str:
        """§4 rung 3, rotations exhausted: the credential is rejected and no
        replacement exists. "If none left, ``blocked`` with the reason" — a
        sticky park waiting on a credential, not a failure the counter sees:
        a retry re-presents the same rejected key."""
        if from_running:
            queue.start_verifying(conn, path, item_id, reason="auth failure")
        return queue.record_auth_blocked(
            conn,
            path,
            item_id,
            attempt,
            now=beat_now(),
            reason=str(exc),
            transport_retries=transport,
        )

    if pause_requested():
        return pause_item()
    # Read after `start_attempt` only because it reads nothing that call
    # writes: the new attempt row has `ended_at IS NULL` and is excluded, and
    # `consecutive_failures` was last moved by the previous attempt's
    # recorder. PREPARE and EXECUTE share this context; COMMIT gets its own
    # `_pinned` below, without it.
    pinned = _pinned(conn, run_id, item_id, root, _prior_attempt(conn, item_id))
    try:
        prepare = executor.run_step(
            item_id, root, assemble_payload("PREPARE", pinned, carry=_orientation(root))
        )
    except TransientBackendError as exc:
        return release_exhausted(exc)
    except AuthFailure as exc:
        return park_auth(exc, from_running=True)
    except EmptyExtraction as exc:
        return record_empty(exc, from_running=True)
    step_done(prepare)
    tripped = over_ceiling()
    if tripped:
        return abort_over_cap(tripped, from_running=True)
    if pause_requested():
        return pause_item()
    try:
        execute = executor.run_step(
            item_id, root, assemble_payload("EXECUTE", pinned, carry=prepare.text)
        )
    except TransientBackendError as exc:
        return release_exhausted(exc)
    except AuthFailure as exc:
        return park_auth(exc, from_running=True)
    except EmptyExtraction as exc:
        return record_empty(exc, from_running=True)
    step_done(execute)
    tripped = over_ceiling()
    if tripped:
        return abort_over_cap(tripped, from_running=True)
    if pause_requested():
        return pause_item()

    queue.start_verifying(conn, path, item_id, reason="EXECUTE finished")
    command, exit_code = run_verify(
        conn, path, run_id, item_id, attempt, root, now=now, item_scope=item_scope
    )

    if exit_code == 2:
        # SPEC.md §3 on-verify rule 1: preconditions unmet, nothing asserted —
        # neither pass nor fail. Parks sticky with the command as what is owed.
        return park_recorded(
            queue.record_precondition_unmet(
                conn,
                path,
                item_id,
                attempt,
                now=now,
                command=command,
                transport_retries=transport,
            ),
            at=now,
        )
    if exit_code != 0:
        at = beat_now()
        return park_recorded(
            queue.record_failure(
                conn,
                path,
                item_id,
                attempt,
                now=at,
                error=f"verify failed ({exit_code}): {command}",
                transport_retries=transport,
            ),
            at=at,
        )

    verdict = receipts.check_gate(
        conn, item_id, tree_sha=receipts.worktree_sha(root, item_scope)
    )
    if verdict.status in ("drop", "control_passed"):
        # The verify itself is lying; a retry re-runs the same lie. Halt.
        return queue.record_halt(
            conn,
            path,
            item_id,
            attempt,
            now=now,
            reason=verdict.detail,
            transport_retries=transport,
        )
    if verdict.status != "ok":
        # 'stale' (tree changed under a passing verify) or a missing/failed
        # receipt: suspicious on an unattended run, but a retry from the last
        # commit can legitimately re-earn the tick — a failure, not a halt.
        at = beat_now()
        return park_recorded(
            queue.record_failure(
                conn,
                path,
                item_id,
                attempt,
                now=at,
                error=f"tick refused ({verdict.status}): {verdict.detail}",
                transport_retries=transport,
            ),
            at=at,
        )

    files, insertions, deletions, staged_paths = stage_all(
        root, None if item_scope is None else isolation.part_pathspec(item_id)
    )
    # The other half of that scope: what the item wrote *outside* its part
    # directory, which the line above cannot see and no commit will take.
    # Captured at the same moment as the footprint, for the same reason (the
    # tree is this item's own writing and COMMIT has no tools to change it)
    # and reported after the commit, below. Serial items are not scanned at
    # all: `stage_all` above already took the whole tree, so there is nothing
    # outside it to lose.
    escaped_paths = () if item_scope is None else out_of_part_changes(root)
    # The item's whole footprint (1b-4): the worktree was reset to the last
    # commit at attempt start (or resumed from a transport-abandoned attempt's
    # tree — still this item's own writing), so the staged name-list at this
    # moment is exactly what this item touched. Captured here — COMMIT has no
    # tools and cannot change the tree. -z: raw NUL-separated names, so
    # core.quotepath never octal-escapes a non-ASCII path into a spurious
    # mismatch.

    commit_payload = assemble_payload(
        "COMMIT",
        _pinned(conn, run_id, item_id, root),
        carry=(
            f"verify: exit 0 — all {len(pinned.verify_commands)} command(s)"
            " passed\n"
            f"staged diff: {files} file(s), +{insertions} -{deletions}"
        ),
    )
    try:
        commit_step = executor.run_step(item_id, root, commit_payload)
    except TransientBackendError as exc:
        # Still in 'verifying' — release accepts that too (the COMMIT step
        # runs there), and the passed verify's receipt survives the abandon.
        return release_exhausted(exc)
    except AuthFailure as exc:
        # Also still in 'verifying' — the park's recorder requires it, and
        # the tick was never granted, so this is a park, not a retraction.
        return park_auth(exc, from_running=False)
    except EmptyExtraction as exc:
        # Also still in 'verifying': the tick was never granted, so a mute
        # COMMIT step is an ordinary recorded failure, not a retraction.
        return record_empty(exc, from_running=False)
    step_done(commit_step, beat=False)
    tripped = over_ceiling()
    if tripped:
        # Still in 'verifying' — the tick was never granted, so the abort is
        # a recorded park, not a retraction.
        return abort_over_cap(tripped, from_running=False)

    # DOC AUDIT, per-item half (SPEC.md §3, 1b-13): the loop writes the dated
    # DEVLOG entry itself — after the staged footprint was captured, so the
    # log never enters a scope diff — and COMMIT will not complete unless the
    # item id appears in it. The grep is a structural obligation; a miss is
    # an ordinary recorded failure riding the §3 breaker, still in
    # 'verifying' with the tick never granted.
    # A DEVLOG.md the §2 parser does not accept is human-authored and
    # read-only (D7), which is a fact about the project, not a crash: the
    # refusal joins the same recorded-failure ladder as a missing entry,
    # naming the refusal so the operator is not sent looking for an id that
    # was never allowed to be written.
    try:
        audit.append_devlog(
            root, item_id, statement, commit_step.text, run_id=run_id, now=now
        )
    except RefusingHumanOverwrite as exc:
        at = beat_now()
        return park_recorded(
            queue.record_failure(
                conn,
                path,
                item_id,
                attempt,
                now=at,
                error=f"doc audit: {exc}",
                transport_retries=transport,
            ),
            at=at,
        )
    if not audit.devlog_mentions(root, item_id):
        at = beat_now()
        return park_recorded(
            queue.record_failure(
                conn,
                path,
                item_id,
                attempt,
                now=at,
                error=f"doc audit: item id missing from {audit.DEVLOG}",
                transport_retries=transport,
            ),
            at=at,
        )

    usages = [u for r in results for u in r.usages]
    _tick(
        conn,
        path,
        item_id,
        attempt,
        now=beat_now(),
        cost_usd=_attempt_cost(usages),
        input_tokens=sum(u.prompt_tokens for u in usages),
        output_tokens=sum(u.completion_tokens for u in usages),
        transport_retries=transport,
        model_served=_served_model(usages),
    )
    info = commit_item(
        root,
        item_id,
        statement,
        body=commit_step.text,
        scope=None if item_scope is None else isolation.part_pathspec(item_id),
    )
    append_event(
        conn,
        path,
        run_id,
        "commit.made",
        item_id=item_id,
        data={
            "sha": info.sha,
            "item_id": item_id,
            "files": info.files,
            "insertions": info.insertions,
            "deletions": info.deletions,
        },
    )
    # Writes that left the item's part directory: reported here because the
    # commit above could not take them and nothing else in the run will. The
    # pathspec is not widened to catch them, because `parts/<item_id>`
    # isolation is what makes a concurrent commit safe at all and widening it
    # reinstates the sibling interleaving `stage_all` documents. The honest
    # outcome is that the work is lost *and said to be lost*. `scope.exceeded` is the
    # event SCHEMA.md §3 admits for "the item's footprint left its scope", and
    # the part directory is precisely a parallel item's scope
    # (`isolation.scope_of`), so this is that event rather than a new type.
    # Emitted after commit.made, like the 1b-4 diff below: advisory, never
    # blocking, and the commit stands either way.
    if escaped_paths:
        append_event(
            conn,
            path,
            run_id,
            "scope.exceeded",
            item_id=item_id,
            data={
                "item_id": item_id,
                "patterns": [f"{isolation.part_pathspec(item_id)}/"],
                "files": list(escaped_paths),
                "detail": "written outside the item's part directory: not"
                " committed, and discarded by the next worktree reset",
            },
        )
    # Post-item scope diff (1b-4): advisory by construction — emitted after
    # commit.made, so the commit already stands whatever falls outside. An
    # unscoped item (no patterns declared) emits nothing.
    patterns = scope.item_patterns(conn, item_id)
    if patterns:
        outside = scope.out_of_scope(staged_paths, patterns)
        if outside:
            append_event(
                conn,
                path,
                run_id,
                "scope.exceeded",
                item_id=item_id,
                data={
                    "item_id": item_id,
                    "patterns": list(patterns),
                    "files": list(outside),
                },
            )
    return "done"
