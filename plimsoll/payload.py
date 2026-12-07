"""The step payload: everything a step's session will ever see, as data (SPEC.md §4).

Split out of ``loop.py`` (SPEC.md §11, DIVERGENCES.md D15). §4's pinned set is
assembled here and nowhere else, which is what makes "a step cannot receive
what this omits" a property of one readable module rather than a habit spread
across the loop.

Two halves, in that order. First the frozen dataclasses and their rendering:
pure, no database and no clock, strings in and one prompt out — which is why
the prompt-lock test can pin the wording of a payload it constructs by hand.
Then ``_pinned``, the one reader that turns an item's rows into the pinned set
the loop will actually send.

Nothing here runs a tool, a command or a backend call.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from plimsoll import assembly, isolation, memory, receipts, supervise
from plimsoll.db import LIVE_VERIFY_SQL
from plimsoll.findings import fence_for
from plimsoll.loop_errors import UnknownStep

STEPS = ("PREPARE", "EXECUTE", "COMMIT")

# The one step that is not in `STEPS`, because `STEPS` is what every attempt
# runs and this is what an attempt runs only after its verify failed against
# work that had finished (`plimsoll/repair.py`). Kept out of the tuple rather
# than appended to it so that "every step of an attempt" still means the three
# it always meant, to the tier table, to the tests that walk it and to a
# reader; `ALL_STEPS` is the set a payload may be assembled for.
REPAIR_STEP = "REPAIR"
ALL_STEPS = (*STEPS, REPAIR_STEP)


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

    ``kind`` is one of three, and no two of them may render as each other.

    - ``'failed'``: a recorded failure, with the retry ladder's position in
      ``attempt_no``/``limit``.
    - ``'interrupted'``: a transport-exhausted abandon (§4 release semantics:
      nothing failed and nothing was judged). Telling a resume that a verify
      failed would send it hunting a failure that did not happen, which is the
      same lie as telling a fresh item it is a retry.
    - ``'conflicted'``: PARALLEL-BUILD.md stage 3. The attempt's work never
      reached the run root at all: `repo.transfer`'s all-or-nothing patch was
      refused because the run root had moved since the worktree was seeded,
      and no verify ran. It rides the §3 breaker exactly as ``'failed'`` does
      and carries the same ladder position, so it is a failure in every sense
      the queue cares about; what differs is the response it calls for.
      Rendering it as ``'failed'`` gives the retry advice that is not merely
      unhelpful but backwards, since the failed block's opening sentence is
      *"doing the same work again is the one response already known not to
      work"* and redoing the work against the moved tree is precisely what a
      conflict asks for.

    ``verify_id``/``command``/``exit_code``/``output`` are populated only when
    the prior attempt died on a verify and a failing receipt for that attempt
    exists. A failure can also be an empty extraction or a doc-audit miss,
    where ``error`` is the whole of what is known and there is no verify to
    name. They are always empty on ``'conflicted'``, because a refused apply
    happens before the verify is reached.

    ``conflict_files`` are the paths ``git apply`` named, carried as data
    rather than left to be read out of ``error``'s prose. They come off the
    ``landing`` field of the ``item.state_changed`` event (SCHEMA.md §3's
    2026-08-02 amendment), which is the record the harness matches on, never
    the reason text.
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
    conflict_files: tuple[str, ...] = ()  # 'conflicted' only; git's own names
    # Which of that attempt's steps the harness ended from outside, and why,
    # as one sentence; ``""`` when none was (`attempt._stopped_sentence`, read
    # off the failed edge's ``stopped`` key, SCHEMA.md §3 schema v31).
    # ``'failed'`` only. It changes what the failure means: a verify that
    # failed against work that was cut off found the work unfinished, which is
    # not the same finding as the work being wrong.
    stopped: str = ""
    # That attempt's repair step, when it took one (`plimsoll/repair.py`):
    # how it ended, as one sentence, and what the step itself reported, both
    # read off the failed edge's ``repair`` key (`attempt._repair_account`).
    # ``'failed'`` only, and ``""`` for an attempt that took none. The note
    # matters most when the repair changed nothing: a step that concludes the
    # check is wrong is told to say so and stop, and this retry is the
    # session that can act on it.
    repair: str = ""
    repair_note: str = ""


@dataclass(frozen=True)
class RepairBrief:
    """What a failed verify found, for the REPAIR step asked to fix it.

    The REPAIR step's ``carry`` (`plimsoll/repair.py` builds it from the
    receipts the failed sequence wrote). Step-specific rather than pinned,
    because it describes one verify sequence of one attempt and is wrong the
    moment that sequence is run again.

    ``passed`` and ``not_run`` are ``(verify id, command)`` pairs. They are
    kept apart because `verify.run_verify` stops at the first non-zero exit:
    a command after the failing one was not run, and listing only what passed
    would let "five passed" read as "five of five".

    ``verify_root`` is where the verify ran when that is not the directory
    the step works in (a serial item works in its own worktree and is
    verified in the run root); ``""`` when the two are the same tree.
    """

    round: int
    limit: int
    verify_id: str
    command: str
    exit_code: int
    output: str = ""
    output_chars: int = 0  # what the receipt recorded, before this slice
    output_truncated: bool = False  # ...and whether that record was itself a tail
    passed: tuple[tuple[str, str], ...] = ()
    not_run: tuple[tuple[str, str], ...] = ()
    execute_note: str = ""
    progress_note: str = ""
    verify_root: str = ""
    # Whether the step can run a command, which is whether its executor owns
    # the tool loop (`PinnedContext.owns_tool_loop`). The harness-owned loop's
    # REPAIR holds `read_file` and `write_file`, both rooted at its worktree
    # (`step_tools._dispatch_tool`): it cannot run the failing command and it
    # cannot read the run root, and a path outside the worktree is
    # `PathEscapesRoot`. Telling it to do either was an instruction it could
    # only fail, so the wording follows the tools. False, the default, is the
    # narrower step.
    runs_commands: bool = False

    def render(self) -> str:
        """The REPAIR input: the failure, the rule, and what backs the rule.

        Three things are said and each is there because its absence has a
        known cost.

        *What failed and what did not.* The failing command by id, its exit
        and what it printed, fenced with `findings.fence_for` like every
        other recorded output in this module, then the commands that passed
        and the ones never reached.

        *That the check is not the step's to change.* A model told which check
        stands between it and a commit has an obvious shortcut, and this is
        the step where the shortcut is nearest. The amendment door
        (`_correction_block`) is deliberately not offered here: a repair that
        concludes the check is wrong is asked to say so and stop, and the
        retry that follows is offered the door with the finding in hand.

        *That it is enforced.* For `_commit_block`'s reason: an instruction
        backed by a consequence is weighed differently from one backed by
        manners. Every sentence in that paragraph is a property of the code
        (`repair.run_round`, `receipts.check_gate`), not a reassurance.
        """
        lines = [
            "The work on this item finished, the harness ran the item's verify"
            " commands, and one of them failed. This step is one bounded chance"
            f" (repair {self.round} of {self.limit}) to fix the cause in place,"
            " on the tree as it stands. If the verify still fails afterwards,"
            " the harness discards this attempt's whole tree and the item"
            " starts again from the last commit.",
            "",
            f"Failed: [{self.verify_id}] `{self.command}`, exit {self.exit_code}",
        ]
        if self.output.strip():
            fence = fence_for(self.output)
            lines += [
                f"What it printed{self._output_note()}:",
                fence,
                self.output.rstrip("\n"),
                fence,
            ]
        else:
            lines.append(
                "It printed nothing the harness captured. A command that"
                " redirects its own output to a file leaves the reason there,"
                " so read the command."
            )
        if self.passed:
            lines.append("Passed before it, and will be run again:")
            lines += [f"- [{vid}] `{command}`" for vid, command in self.passed]
        if self.not_run:
            lines.append(
                "Not run yet, because the sequence stops at the first failure."
                " These must pass too:"
            )
            lines += [f"- [{vid}] `{command}`" for vid, command in self.not_run]
        if self.verify_root and self.runs_commands:
            lines += [
                "",
                f"The verify ran in `{self.verify_root}`, not in the directory"
                " you are working in. Files it wrote there (logs, reports,"
                " build output) can be read at that path. Edit nothing there:"
                " only changes in your working directory are carried over.",
            ]
        lines += [
            "",
            "What to do:",
            (
                "- Find out why that command fails, by reading its output and"
                " running it yourself if you need to, and fix the cause in the"
                " work."
                if self.runs_commands
                else "- Find out why that command fails, from its output above"
                " and the files in your working directory, and fix the cause"
                " in the work. You cannot run commands in this step, and paths"
                " outside your working directory cannot be read."
            )
            + " Keep the fix as small as the cause allows. Everything that"
            " passed must still pass.",
            "- The check is not yours to change. Do not weaken, skip, delete,"
            " disable or special-case the failing check, or any test, fixture,"
            " expected value or script it reads, and do not make the work"
            " behave differently when it is being verified. Changing an"
            " expected value is right only when the item itself calls for the"
            " new value, and then say so in your note.",
            "- The verify commands are frozen and `plimsoll amend-verify` is"
            " not available to this step. If you establish that the check"
            " itself is wrong, so that no correct work can satisfy it, change"
            " nothing to get round it: say what you found in your closing"
            " note and stop. The next attempt is offered the correction path.",
            "- Reply with a short note saying what the cause was and what you"
            " changed.",
            "",
            "This is enforced, not merely asked. When this step ends the"
            " harness runs the full verify sequence again from the first"
            " command, against the tree you leave. A command whose assertion"
            " count is lower than it was before this step parks the item as a"
            " verify that covers less than it did. If the item's verify"
            " commands changed during this step, the repair is refused. A step"
            " that changes nothing is not verified again. The files this step"
            " changes are named in the run's record.",
        ]
        if self.execute_note.strip():
            fence = fence_for(self.execute_note)
            lines += [
                "",
                "The EXECUTE step's closing note, verbatim (its own account,"
                " written before the verify ran):",
                fence,
                self.execute_note.strip(),
                fence,
            ]
        if self.progress_note.strip():
            fence = fence_for(self.progress_note)
            lines += [
                "",
                "This attempt's progress note so far (the agent's own account,"
                " evidence of nothing):",
                fence,
                self.progress_note.rstrip("\n"),
                fence,
            ]
        return "\n".join(lines)

    def _output_note(self) -> str:
        """`StepPayload._output_note`'s disclosure, for this brief's slice."""
        shown = len(self.output)
        parts = []
        if shown < self.output_chars:
            parts.append(f"last {shown} of {self.output_chars} recorded characters")
        if self.output_truncated:
            parts.append(
                f"the record is itself the last {receipts.OUTPUT_TAIL_CHARS}"
                " characters of a longer stream"
            )
        return f" ({'; '.join(parts)})" if parts else ""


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
    # SPEC.md §6's index (schema v22, notes/memory-design.md §4.3/§9.13):
    # durable memos in scope plus this run's probe observations, rendered by
    # `memory.render_index_body`. Pinned rather than condensable — the design
    # note's §9.13 open question, resolved by the operator: an unobserved
    # probe must never quietly age out of what a step sees and re-render as
    # "no answer", because that is R1 (the record went stale) reopened one
    # layer up. Reaches the delegate path through the same route every other
    # pinned field does: `StepPayload.render()` is the whole of what
    # `DelegateExecutor` sends on stdin (`plimsoll/executor.py`), so a field
    # rendered here needs no second route to reach it.
    memory_index: str = ""
    # ``(document, fragment path)`` for every document this item declared it
    # contributes to (schema v19, PARALLEL-BUILD.md stage 4).
    #
    # Rendered, where `part_scope` above is not, and the difference is the
    # whole reason this field exists. A parallel item's constraint is one
    # directory and the planner writes it into the item's statement; this one
    # is a path the agent cannot derive, because the fragment lives under the
    # item's own id and ids are mechanical (`plan.item_id`, a hash of the run
    # id and the ordinal). An instruction that asks for something the agent has
    # never been shown is `verify_ids` above, one level in, and LATER.md's
    # "unreachable machinery" three levels out: the checklist would declare the
    # document, the agent would write the shared file because that is what the
    # statement asks for, and every landing would be refused.
    assembles: tuple[tuple[str, str], ...] = ()
    # `plimsoll/repomap.py`'s rendered section: a bounded, ranked structural
    # map of the tree this step works in (COMPARISON.md axis 19, SPEC.md §4's
    # "Repo context" paragraph, which has asked for one since the first draft).
    #
    # **Pinned rather than carried, and that is the decision worth defending.**
    # ``carry`` is the obvious home: it already holds "repo orientation for
    # PREPARE", it is free text, and putting the map there would change no
    # field and no default. It is also the wrong home, twice over. First,
    # ``carry`` is *step-specific*, and PREPARE's is the only one that is about
    # the repository: EXECUTE's carry is PREPARE's returned note, so a map in
    # ``carry`` reaches the step that plans and not the step that writes the
    # code. Second, ``carry`` is not in §4's exempt set, so the one field
    # holding the step's orientation to the codebase would be the first thing a
    # condenser could summarise away, and an agent working from a summarised
    # map would be working from a description of an index rather than an index.
    #
    # What the choice costs is real and is the reason for the default: this is
    # a change to what every step is guaranteed. Every construction site that
    # predates it keeps rendering exactly as it did, because ``""`` renders
    # nothing at all, which is also what an empty tree and a caller with no run
    # root produce.
    #
    # Built by the caller, not here. `_pinned` below reads rows; the map is a
    # function of the *tree*, and this module runs no tool and touches no
    # filesystem (see the module docstring). `loop.run_item` composes
    # `repo.tracked_files` with `repomap.build_map` and hands the result down.
    repo_map: str = ""
    # True when the executor running this item owns its own tool loop (the
    # delegate, SPEC.md §16): the harness then cannot bound a command the
    # agent runs, so the agent is told to (`_commands_block`). False, the
    # default, for the harness-owned loop, whose shell tool carries its own
    # timeout and whose steps are capped at 25 calls, and for every payload
    # built before 2026-12-06, which therefore renders as it always did.
    owns_tool_loop: bool = False
    # Where this item's progress note lives, relative to the directory the
    # step works in (`notes.live_relpath`); ``""`` renders nothing. Set
    # together with ``owns_tool_loop`` by `loop.run_item`: a note costs tool
    # calls, which a delegate session has and a 25-call step does not.
    progress_note_path: str = ""
    # The note the previous attempt of this item left, already cut to
    # `notes.NOTE_PAYLOAD_CHARS`; ``""`` when there was none. Pinned for
    # `prior_attempt`'s reason: a retry needs its bearings in PREPARE, and
    # they must not be condensable away. Read off disk by the caller, not
    # here, because this module touches no filesystem.
    prior_note: str = ""


@dataclass(frozen=True)
class StepPayload:
    """Everything a step's session will ever see, as data.

    ``carry`` is the one step-specific field: repo orientation for PREPARE,
    PREPARE's returned note for EXECUTE, diff stat + verify outcome for
    COMMIT, and the failed verify (`RepairBrief.render`) for REPAIR. There is
    no transcript field on purpose.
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
            f"{self._commit_block()}"
            "Pinned context:\n"
            f"## Goal\n{self.pinned.goal}\n\n"
            f"## Current item\n{self.pinned.item_id} "
            f"[{self.pinned.state}] — {self.pinned.statement}\n\n"
            f"## Verify\n{verify}\n\n"
            f"{self._memory_block()}"
            f"{self._repo_map_block()}"
            f"{self._assembles_block()}"
            f"{self._prior_attempt_block()}"
            f"## Open blocked items (do not re-attempt)\n{blocked}\n\n"
            f"{self._findings_block()}"
            f"{self._commands_block()}"
            f"{self._progress_note_block()}"
            f"## {self.step} input\n{self.carry}\n"
        )

    def _commands_block(self) -> str:
        """Every command must be able to end, said to the agent that runs them.

        Run ``r_21c46b3f3730``, item ``i_f1bd31daf757``: PREPARE ran a
        graphical program with no exit condition in the foreground, in a loop
        over three seeds, and the step sat there for fifteen minutes until an
        operator closed the windows by hand. Nothing had told the agent that a
        command with no end is a step with no end, and on the delegate route
        the harness cannot bound the command for it: the CLI owns the tool
        loop (SPEC.md §16).

        Rendered only for an executor that owns its loop
        (``PinnedContext.owns_tool_loop``) and never for COMMIT, which has no
        tools. The two thresholds are `supervise`'s own constants, read here
        so the sentence cannot drift from what the harness does, and they are
        stated as facts about the run for the reason `_commit_block` gives: an
        instruction backed by a consequence is weighed differently from one
        backed by manners.

        This is a prompt and prompts are not guarantees. What does not depend
        on the agent complying is `supervise.run_supervised`: the alert, the
        stop, and the kill of everything a step leaves running.
        """
        if not self.pinned.owns_tool_loop or self.step == "COMMIT":
            return ""
        alert_min = int(supervise.TOOL_CALL_ALERT_S // 60)
        stop_min = int(supervise.NO_PROGRESS_STOP_S // 60)
        return (
            "## Commands you run\n"
            "Every command you run must be able to end by itself. Anything "
            "that might not (a server, a watcher, a graphical or interactive "
            "program, a test or build with no bound of its own) gets an "
            "explicit timeout sized to the job, for example `timeout 300 "
            "<command>`. This session has no display: a program that needs a "
            "window must bring its own (`xvfb-run`) and still needs a way to "
            "exit. Run in the background only jobs that are genuinely long, "
            "and check on them; do not sit in the foreground on a command "
            "with no bound. Leave nothing running when the step ends.\n"
            "This is enforced, not merely asked. When this step ends, for any "
            "reason, the harness kills every process the step started, before "
            "the verify commands run. A single command still in the "
            f"foreground after {alert_min} minutes is reported to the "
            f"operator, and a step that shows no activity at all for "
            f"{stop_min} minutes is stopped where it stands.\n\n"
        )

    def _progress_note_block(self) -> str:
        """The progress note: the agent's to keep, and evidence of nothing.

        `plimsoll/notes.py` holds where the file lives and why. Two blocks
        can come out of here and either can come alone.

        *Keep one*, when ``progress_note_path`` is set. The path is relative
        to the directory the step is working in, which is the only path the
        agent can be given that is right in an item's worktree and in the run
        root alike.

        *What the last attempt left*, when ``prior_note`` is set. Fenced with
        `findings.fence_for`, for the reason failing verify output is: the
        note is text a model wrote, and it must not be able to forge the
        structure of the prompt that carries it.

        **The rule, stated where the note is introduced, to both readers of
        this prompt: a note never moves an item's state.** The harness reads
        it for an operator and for a retry and for nothing else. It is said
        to the agent twice, once per block, because the failure it prevents
        comes in two shapes: an agent that writes "done" in a note and stops,
        and a retry that reads "done" in a note and believes it.

        Empty for COMMIT, on `_prior_attempt_block`'s reasoning: no tools, the
        work is already written, and every line here is re-billed per step.
        """
        if self.step == "COMMIT":
            return ""
        out = ""
        if self.pinned.progress_note_path:
            out += (
                "## Progress note (keep it as you work)\n"
                f"Keep a short running note at `{self.pinned.progress_note_path}`"
                " (relative to the directory you are working in; create it if "
                "it is not there) and append to it at each milestone, a few "
                "lines each time: what is done, what you are doing now, and "
                "anything you are blocked on. Append, never rewrite. The "
                "harness copies it out when the step ends, however it ends, "
                "shows the latest entry to the operator while you work, and "
                "hands it to the next attempt of this item if there is one, "
                "so write it for a reader who has none of your context. It is "
                "under a directory git ignores: it is never committed and is "
                "no part of what you deliver.\n"
                "The note is evidence of nothing. No note moves this item's "
                "state, and writing that something is done does not make it "
                "so: only the verify commands above decide that.\n\n"
            )
        if self.pinned.prior_note and self.step != REPAIR_STEP:
            # Not for REPAIR. That note is an earlier attempt's, about a tree
            # that was reset; this step is fixing the tree in front of it and
            # is handed this attempt's own note in its input instead.
            fence = fence_for(self.pinned.prior_note)
            out += (
                "## The previous attempt's progress note\n"
                "The last attempt of this item kept the note below as it "
                "worked. It is that session's own account, for your bearings "
                "only: nothing in it was checked, it may describe work that "
                "is not in the tree you have now, and it is evidence of "
                "nothing. Check the tree before relying on any line of it.\n"
                f"{fence}\n{self.pinned.prior_note.rstrip(chr(10))}\n{fence}\n\n"
            )
        return out

    def _commit_block(self) -> str:
        """The one git operation the harness keeps for itself (SPEC.md §9).

        "One item, one commit" is stated in `loop.py`'s docstring as "the
        COMMIT session summarizes for the commit body; the git commit itself
        is made mechanically by the harness, citing the item id", and nothing
        ever said so to the agent. On the delegate path (SPEC.md §16) the
        agent owns its own tool loop and runs with
        ``--permission-mode bypassPermissions``, so nothing stops it reaching
        for git — and a step named COMMIT is an invitation. Run
        r_bf597934b31e committed twice for every one of its six items: the
        delegate's own commit with a model-chosen subject and the operator's
        git identity on it, then the harness's.

        That is not a cosmetic duplication. The delegate's commit takes the
        item's real diff, so the harness's mechanical commit is left holding
        DEVLOG.md and whatever the verify dropped — and the property
        DESIGN-DEBT.md files as an axis where this project is ahead, a
        derived subject under a distinct unsigned identity, ends up on the
        commit that contains none of the work while the work itself carries
        an ambient identity and a subject a model chose.

        Rendered for every step, not only COMMIT. PREPARE and EXECUTE hold
        the same tools and the same worktree, and an instruction that arrives
        only at the step named after the mistake arrives too late.

        This is a prompt and prompts are not guarantees.
        ``isolation.COMMIT_LOCK`` is a ``threading.RLock`` and the delegate is
        another process, so nothing in the harness can currently exclude it
        from git; what closes that is enforcement, and it is not here.

        **2026-08-04 (ROADMAP.md #2): it is now also a consequence.** Nothing
        here excludes anyone from git, and nothing added since does. What the
        harness gained is the ability to *notice*: `loop._foreign_commit`
        reads HEAD at the start of the item's landing and compares it before
        the mechanical commit, and a movement it did not make refuses the tick
        and rewinds the branch. So the last sentence of the block below is no
        longer an appeal to good manners, and saying so is the point of
        writing it down: an instruction whose only backing is politeness is
        one a model may reasonably weigh against the task in front of it,
        while a stated consequence is a fact about the run. The detection is
        still not exclusion, and a step determined to commit can still commit;
        what it can no longer do is have that commit pass for the harness's.
        """
        return (
            "## The commit is the harness's, not yours\n"
            "One item, one commit, and the harness makes it: after this step "
            "it stages the worktree and commits under a subject it derives "
            "from the item id, as an identity that marks the work as an "
            "agent's. Do not run `git commit`, `git add`, `git reset`, `git "
            "stash` or anything else that writes to git history or the index. "
            "A commit you make carries whatever git identity is ambient and a "
            "subject nobody derived, and it takes the diff out of the "
            "harness's commit, which then records the item as having changed "
            "almost nothing. Leave your work in the worktree; that is what "
            "gets committed. " + self._reading_git() + "\n"
            "This is checked, not merely asked. If the run root's history "
            "moves during this item's landing and the harness did not move "
            "it, the item's tick is refused, the branch is put back where it "
            "was, and the attempt is recorded as failed no matter how well "
            "the work itself went.\n\n"
        )

    def _reading_git(self) -> str:
        """Whether this step can go and look, which is not the same per step.

        The sentence this replaces said "Reading git is fine and often useful"
        to every step. It is true of PREPARE and EXECUTE, which hold tools and
        work in the item's worktree. It became false for COMMIT when
        `step_tools.CONTINUES_SESSION` stopped that step resuming the work
        phase's session (2026-08-06): COMMIT holds no tools on either executor
        path, so an invitation to inspect is an invitation it cannot accept.

        Run ``r_c393aac18630`` is what this is written against. Sixteen items,
        Opus, no resumed session, and **21 lines of literal ``<invoke ...>``
        tool-call markup in the commit bodies**, git output and all, against
        zero on the two runs that preceded it. The model was told looking was
        useful, could not look, and emitted the attempt as prose into a commit
        message that is now permanent. The baseline run had the transcript and
        never needed to ask.

        So the fix is not to make COMMIT quieter but to stop asking it a
        question it cannot answer, and to name what it does have instead. All
        three inputs already reach it: the item statement, ``carry`` (the diff
        stat and verify outcome), and EXECUTE's returned note, which existed
        from the beginning and which nothing read until the same day.
        """
        if self.step != "COMMIT":
            return (
                "Reading git — `git status`, `git log`, `git diff` — is fine "
                "and often useful."
            )
        return (
            "**You have no tools in this step and cannot run anything, git "
            "included.** Do not attempt a tool call: an attempted call is not "
            "executed, it is written into the commit message as text, where it "
            "stays. Write the body from what is already in this payload and "
            "nothing else: the item statement above, the staged diff and "
            "verify outcome in the input at the end, and the note the previous "
            "step returned. If something is not in those, it does not go in "
            "the message."
        )

    def _memory_block(self) -> str:
        """SPEC.md §6's index: what this run knows, and what it has re-checked.

        Empty when nothing is pinned (``memory_index == ""``, the default
        every pre-v22 construction site keeps), so a payload built without a
        database read — a unit test's hand-built `PinnedContext`, or a step
        payload assembled before the memory store existed — renders exactly
        as it always did. `memory.render_index_body` is what fills this in
        `_pinned` below.
        """
        if not self.pinned.memory_index:
            return ""
        return f"## Memory\n{self.pinned.memory_index}\n\n"

    def _repo_map_block(self) -> str:
        """The structural map of the tree, for the steps that can act on it.

        Carries its own ``## Repository map`` heading, unlike every other block
        here, and deliberately: the heading's neighbouring lines state what the
        map read, what it did not read, how it ranked and what it left out, and
        those caveats have to move with the builder that makes them true. A
        heading written here and a body written in `plimsoll/repomap.py` is two
        places for one claim, which is how the claim and the code drift apart.

        Empty for COMMIT, following `_assembles_block` and
        `_prior_attempt_block`. COMMIT has no tools on either executor path
        (`step_tools.delegate_tool_argv`), runs after the verify has passed and
        summarizes work already written; a map of the codebase can change
        nothing it does, and every line here is re-billed per step (SPEC.md
        §4). That is also the arithmetic behind `repomap.BUDGET_CHARS`, which
        is costed against two steps an attempt rather than three.
        """
        if not self.pinned.repo_map or self.step == "COMMIT":
            return ""
        return f"{self.pinned.repo_map}\n\n"

    def _assembles_block(self) -> str:
        """Where this item's contribution to a shared document actually goes.

        PARALLEL-BUILD.md stage 4. The checklist declares the document
        assembled from parts and the harness renders it whole at the landing;
        what remains is telling the agent, because the fragment path contains
        the item's own mechanical id and nothing else in the prompt shows a
        path it could write. Without this block the feature is authored,
        stored, enforced and unreachable: the statement says "record the
        divergence in DIVERGENCES.md", the agent writes DIVERGENCES.md, and
        `assembly.direct_writes` refuses the landing every time.

        Empty for COMMIT, following `_prior_attempt_block`: that step has no
        tools, the writing is already done and applied, and every line here is
        re-billed per step (SPEC.md §4).
        """
        if not self.pinned.assembles or self.step == "COMMIT":
            return ""
        lines = [
            "## Documents assembled from parts",
            "This run's checklist says the harness assembles the document(s)"
            " below from one fragment per contributing item. Write your"
            " fragment; do not create or edit the document itself.",
        ]
        for document, fragment in self.pinned.assembles:
            lines.append(f"- `{document}` -> write your part at `{fragment}`")
        lines.append(
            "Your fragment holds your entry and nothing else: no copy of the"
            " document, no other item's entry, no separator. When this item"
            " lands, the harness renders the whole document from every"
            " contributing item's fragment in checklist order, so writing the"
            " document itself would be overwritten by that render and your"
            " landing is refused rather than allowed to do it silently. If the"
            " document needs a title or a table header and this is the"
            " earliest contributing item, put it at the top of your fragment."
        )
        return "\n".join(lines) + "\n\n"

    def _prior_attempt_block(self) -> str:
        """What the last attempt of this item did, for the attempt repeating it.

        Empty on a first attempt (``prior_attempt is None``) and empty for
        COMMIT. COMMIT is declared with no tools on both executor paths
        (`step_tools.delegate_tool_argv`), runs only after the verify has passed,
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

        Three kinds, three blocks, and the routing is the whole of the safety
        property: an interrupted resume must not be told a verify failed, and a
        conflicted apply must not be told to question a verify that never ran
        (`_conflict_block`).
        """
        prior = self.pinned.prior_attempt
        if prior is None or self.step in ("COMMIT", REPAIR_STEP):
            # REPAIR as well as COMMIT, for a different reason. What REPAIR is
            # fixing is this attempt's own failed verify, which its input
            # carries; an earlier attempt's failure beside it would be two
            # failures to read and one of them about a tree that is gone. And
            # this block ends with the amendment door, which a repair step is
            # the one step not offered (`RepairBrief.render`).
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
        if prior.kind == "conflicted":
            return self._conflict_block(prior)
        lines = [
            f"## Previous attempt (this is attempt {prior.attempt_no} of"
            f" {prior.limit})\n"
            "This item has been attempted and failed. Doing the same work "
            "again is the one response already known not to work, so read what"
            " that attempt got before choosing what to do."
        ]
        if prior.stopped:
            # Before the verify line, because it changes how to read it. The
            # opening sentence above is right about a failure that judged
            # finished work and wrong about this one.
            lines.append(
                "- that attempt was cut off: the harness stopped "
                f"{prior.stopped} before the step finished. What failed below "
                "was checked against work that was still in progress, so the "
                "work being unfinished is the likelier reading than the work "
                "being wrong. Picking it up again is a reasonable response "
                "here; find out first why the step stalled, so this attempt "
                "does not stall the same way."
            )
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
        if prior.repair:
            # After the failure itself and before the harness's reading of it.
            # The tree that step worked on was reset with the rest of the
            # attempt, so this is an account and not a state to resume.
            lines.append(
                "- A repair step was also tried on that attempt's tree, before"
                f" the tree was reset. How it ended: {prior.repair}."
            )
            if prior.repair_note:
                fence = fence_for(prior.repair_note)
                lines += [
                    "- what that repair step reported (its own account, checked"
                    " by nothing; if it says the check is wrong, establish that"
                    " yourself before acting on it):",
                    fence,
                    prior.repair_note.rstrip("\n"),
                    fence,
                ]
        if prior.suspect:
            # The harness's own sentence, not a paraphrase: `record_failure`
            # emits this same string as `verify.suspect` when the item parks,
            # and two copies of a judgement drift.
            lines.append(f"- the harness's own read: {prior.suspect}")
        return "\n".join(lines) + "\n\n" + self._correction_block(prior)

    def _conflict_block(self, prior: PriorAttempt) -> str:
        """The last attempt's work never landed: the tree moved under it.

        PARALLEL-BUILD.md stage 3, *"the conflict detail in the retry's
        prior-attempt context so the retry knows the tree moved"*. Stage 2
        already put `git apply`'s file names into the attempt's ``error``, and
        that text already reached here, so the names were never the missing
        part. What was missing is that they arrived under the failed block's
        opening sentence, which tells the retry that doing the same work again
        is the one response already known not to work. For a refused apply that
        is backwards: nothing judged the work, and redoing it against the tree
        as it now stands is the whole of the correct response.

        Three claims this block makes that the failed block cannot, each of
        which is a property of the code and not a reassurance:

        - **The run root did not change.** ``repo.transfer`` refuses ``--3way``
          precisely so an apply is all-or-nothing, and `TransferConflict`
          leaves ``into`` untouched.
        - **The last attempt's files are gone.** `repo.open_work_tree` is per
          attempt, and `loop.run_item` gives the worktree back in a ``finally``
          on every ending. The retry's worktree is seeded from the run root's
          content, which already holds whatever moved. Saying the work survives
          would be one more banner that lied, and the retry would go looking
          for files that are not there.
        - **There is no verify to read or to correct.** The apply is the first
          act of the landing, so a conflict happens before any verify runs.
          `_correction_block` is not rendered from here and could not usefully
          be: ``verify_id`` is empty, and pointing a conflicted retry at
          `amend-verify` would invite it to replace a check that never spoke.

        Deliberately silent about *why* the tree moved. In a batch it is
        usually a sibling landing first, and the harness does not know that.
        Run ``r_136b30b1ef70`` conflicted on a serial run, where no sibling
        exists: finding F-73 traced it to the item's own verify writing into
        the run root during the step that verify gates, and F-58 to a
        ``plimsoll finding`` call regenerating a run-root document mid-step.
        Naming a cause the harness cannot observe is how a diagnosis becomes a
        lie, so this names the files and lets the agent read them.
        """
        files = "\n".join(f"- `{name}`" for name in prior.conflict_files) or (
            "- (git named no file)"
        )
        return (
            f"## Previous attempt (conflicted, not judged; this is attempt"
            f" {prior.attempt_no} of {prior.limit})\n"
            "The last attempt of this item finished its work and the work never"
            " landed. The harness moves an item's work into the run root as one"
            " all-or-nothing patch, and that patch was refused: the run root had"
            " moved since this item's work began. The files git named:\n"
            f"{files}\n"
            "\n"
            f"Recorded as: {prior.error}\n"
            "\n"
            "What follows from that, and why this is not an ordinary failed"
            " attempt:\n"
            "- **Nothing judged your work.** No verify ran. There is no failing"
            " check to read, and none to correct.\n"
            "- **The run root is unchanged by that attempt.** The patch is"
            " all-or-nothing, so none of it applied.\n"
            "- **That attempt's files are gone.** It worked in a worktree that"
            " did not outlive it. You have a fresh one, seeded from the run root"
            " as it now stands, which already contains whatever moved.\n"
            "- **Redoing the work is the right response here**, which it is not"
            " after a failed verify. Read the files listed above as they are"
            " now, before redoing it: the versions your last attempt started"
            " from are not the versions you have.\n"
            "If your own step or verify writes into the run root rather than"
            " into this worktree, that is enough to cause this on its own, with"
            " no other item involved. Write into the worktree.\n\n"
        )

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
            # Not for REPAIR, the one step that may not amend the verify it
            # has just been told is failing (`plimsoll/repair.py`).
            f"{'' if self.step == REPAIR_STEP else self._amend_block()}"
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
    if step not in ALL_STEPS:
        raise UnknownStep(f"step must be one of {ALL_STEPS}, got {step!r}")
    return StepPayload(step=step, pinned=pinned, carry=carry)


def _pinned(
    conn: sqlite3.Connection,
    run_id: str,
    item_id: str,
    root: Path | None = None,
    prior_attempt: PriorAttempt | None = None,
    repo_map: str = "",
) -> PinnedContext:
    # ``repo_map`` arrives already rendered rather than being built from
    # ``root`` here, and the module docstring is the reason: nothing in this
    # file runs a tool or reads the filesystem, and the map needs both a ``git
    # ls-files`` and a read of every Python file in the tree. Defaulting to
    # ``""`` also means the COMMIT payload, which is not shown the map, does
    # not pay a tree scan to build one that will not be rendered.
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
        memory_index=memory.render_index_body(conn, run_id),
        # The write door for a parallel item (see `PinnedContext.part_scope`).
        # Read per step rather than passed down from `run_item` so every
        # payload constructed here carries it, including the COMMIT payload,
        # whose step has no tools and for which it is therefore inert.
        part_scope=(
            isolation.part_pathspec(item_id)
            if isolation.is_parallel(conn, item_id)
            else ""
        ),
        assembles=tuple(
            (document, assembly.fragment_relpath(item_id, document))
            for document in assembly.documents_for(conn, item_id)
        ),
        repo_map=repo_map,
    )
