"""Supervising one delegate step by what it is doing, not by how long it has run.

Until 2026-12-06 a delegate step was one ``claude -p --output-format json``
process killed at a wall-clock timeout, and run ``r_21c46b3f3730`` showed every
way that is wrong at once:

- two EXECUTE steps (``i_0b0fb45de95e``, ``i_f1bd31daf757``) were killed at
  exactly 3600 s while working normally, the record said ``EXECUTE finished``,
  and their usage was lost, because the json format prints once, at exit;
- a PREPARE step sat for about fifteen minutes on one foreground command (a
  graphical program with no exit condition, in a loop over three seeds) at
  roughly 40% CPU, so nothing that watched the process tree for activity
  would have called it stuck, and nothing did;
- after one kill a test sweep the agent had started was still running while
  the harness's verifies began.

This module is the replacement, in three parts.

**The stream** (`StreamState`). The step runs with ``--output-format
stream-json --verbose --include-partial-messages`` and its stdout is read a
line at a time. What that stream carries was measured, not assumed:
``notes/claude-stream-json-spike-2026-12-06.md`` holds the commands and the
output. From it this keeps the time of the last event, the tool calls in
flight, and usage per message, so a step that is stopped can still say what it
had spent.

**Liveness** (`run_supervised`). Two signals raise an alert and leave the step
running: no stream event for `SILENCE_ALERT_S` with no tool call in flight, and
one tool call in flight for `TOOL_CALL_ALERT_S`. The second is read off the
stream and is therefore blind to how busy the process tree is, which is the
property the graphical case needs. A step is stopped only after
`NO_PROGRESS_STOP_S` with no progress at all, or at `STEP_BACKSTOP_S` of wall
clock, and a stop is reported as a stop (`Stop`), never as a finished step.

**Cleanup** (`reap_tree`). When a step ends, for any reason, every process it
started is killed before the caller gets its result, which is before any
verify runs. The CLI puts each tool command in a session of its own (measured:
the spike's ``python3 -c 'time.sleep(90)'`` had its own SID and PGID and
outlived a SIGKILL of the CLI, reparented to the user's systemd), so neither a
process group nor a session per step reaches them. What does is the tree
itself: `footprint.TreeSampler` already walks it once a second, and now
remembers every process it saw there by pid and start time.

Nothing here knows about items, attempts or the database. `executor` turns a
`Supervised` into a `StepResult`, and `attempt` turns the signals into events.
"""

from __future__ import annotations

import json
import os
import queue
import signal
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from plimsoll import footprint
from plimsoll.turn import Usage

__all__ = [
    "NO_PROGRESS_STOP_S",
    "SILENCE_ALERT_S",
    "STEP_BACKSTOP_S",
    "TOOL_CALL_ALERT_S",
    "Limits",
    "Liveness",
    "Stop",
    "StreamState",
    "Supervised",
    "ToolInFlight",
    "reap_tree",
    "run_supervised",
]

# --- the thresholds, all of them, in one place ------------------------------
#
# Each is defended from run r_21c46b3f3730 or from the spike, and each is a
# default: `Limits` carries them, so a caller (or a test) can say otherwise
# without editing this file.

# No stream event at all, with no tool call in flight, for this long: alert.
#
# With ``--include-partial-messages`` the stream ticks many times a second
# while the model is generating and once per tool call otherwise, so with no
# tool in flight the only quiet stretches are the wait for a first token and
# the CLI's own housekeeping, both measured in seconds in the spike (inside a
# turn and outside a tool call, the longest gap in eight short haiku captures
# was 1.2 s; a long opus session was not captured). Five minutes of nothing
# is two orders of magnitude past that. It is also the case
# a tool-call clock cannot see: a session whose turn has ended and whose
# process is still alive waiting on a background job (measured, capture s4).
SILENCE_ALERT_S = 300.0

# One tool call in flight for this long: alert.
#
# The case is r_21c46b3f3730's PREPARE, fifteen minutes inside one foreground
# shell command. At ten minutes the alert would have reached the operator
# five minutes before they found the windows by hand. Lower would alert sooner
# and would also alert on an honest eight-minute test sweep, and an alarm that
# shows on healthy runs is wallpaper within a day (`progress._alarms`); the
# whole steps that run finished took between 15 s and 31 minutes, so a single
# command of ten is unusual without being impossible. This is the threshold
# with the least evidence under it and the first one to tune. One thing it
# does not rest on: the CLI's shell tool describes ten minutes as its longest
# foreground timeout, the spike did not test that, and the fifteen-minute
# command above says it is not a bound to rely on. Subagent calls
# (`SUBAGENT_TOOLS`) are exempt: they are long by design and their own tool
# calls are tracked individually.
TOOL_CALL_ALERT_S = 600.0

# No progress at all for this long: stop the step.
#
# The number is the old `DELEGATE_STEP_TIMEOUT_S`, re-aimed. An hour used to
# mean "an hour since the step started", which killed two working steps. It
# now means an hour in which the stream produced nothing whatever, or an hour
# inside one tool call. Six times the longest alert threshold, so an operator
# has had fifty minutes with the alert in hand before the harness acts by
# itself.
NO_PROGRESS_STOP_S = 3600.0

# The far wall-clock backstop. Reached only by a step that keeps producing
# events and never ends, which liveness cannot distinguish from work. Four
# hours is four times the hour at which r_21c46b3f3730's two working steps
# were killed, and about eight times the longest step that run finished
# (1838 s, from its event stream). It is also the value the main checkout's
# constant was raised to by hand that day, as a stopgap.
STEP_BACKSTOP_S = 14400.0

# Between SIGTERM and SIGKILL when a step is stopped. The CLI exited 0.7 s
# after a SIGTERM in the spike (capture s2) and cleaned up its own background
# task on the way; five seconds is room for that and no more.
STOP_GRACE_S = 5.0

# How often the supervisor wakes when the stream is quiet. It is also the
# resolution of every threshold above, which are all hundreds of seconds.
POLL_S = 1.0

# At most this many alerts from one step. Each is a real quiet stretch, but a
# step that alternates five quiet minutes with one event would otherwise
# alert for as long as it ran.
QUIET_ALERTS_PER_STEP = 3

# Tool names that hand work to a subagent. Exempt from the tool-call clock;
# see `TOOL_CALL_ALERT_S`. Both names, because the CLI has used both (the
# spike's 2.1.333 emits ``Agent`` and lists ``Task`` in its tool table).
SUBAGENT_TOOLS = frozenset({"Agent", "Task"})

# How much of a tool call's input an alert carries.
TOOL_SUMMARY_CHARS = 160

# How much raw stdout is kept for the two readers that need it: the diagnostic
# in a failure's text, and the fallback for a CLI that printed one JSON object
# instead of a stream. A real stream is megabytes; its head is enough for both.
_HEAD_CHARS = 65_536
_STDERR_CHARS = 16_384

# How many times `reap_tree` looks again for something that forked while it
# was killing, and how long it waits between looks.
_REAP_ROUNDS = 5
_REAP_PAUSE_S = 0.05


@dataclass(frozen=True)
class Limits:
    """The thresholds one supervised step runs under. Defaults are the module's."""

    silence_alert_s: float = SILENCE_ALERT_S
    tool_call_alert_s: float = TOOL_CALL_ALERT_S
    no_progress_stop_s: float = NO_PROGRESS_STOP_S
    backstop_s: float = STEP_BACKSTOP_S
    stop_grace_s: float = STOP_GRACE_S
    poll_s: float = POLL_S
    max_alerts: int = QUIET_ALERTS_PER_STEP


@dataclass(frozen=True)
class ToolInFlight:
    """One tool call the stream has shown starting and not yet finishing."""

    id: str
    name: str
    summary: str
    started_at: float  # on the supervisor's monotonic clock

    @property
    def subagent(self) -> bool:
        return self.name in SUBAGENT_TOOLS

    def describe(self) -> str:
        return f"{self.name}: {self.summary}" if self.summary else self.name


@dataclass(frozen=True)
class Liveness:
    """One alerting signal from a step that is still running.

    ``kind`` is ``'silence'`` or ``'tool_call'``. Either way the step was left
    alone: this is something for an operator to look at, not a decision.
    """

    kind: str
    quiet_s: float
    threshold_s: float
    tool: ToolInFlight | None = None
    tool_running_s: float | None = None
    events: int = 0

    def data(self) -> dict[str, Any]:
        """The ``step.quiet`` payload (SCHEMA.md §3), minus the step's name."""
        return {
            "signal": self.kind,
            "quiet_s": int(self.quiet_s),
            "threshold_s": int(self.threshold_s),
            "tool": self.tool.name if self.tool else None,
            "tool_input": self.tool.summary if self.tool else None,
            "tool_running_s": (
                None if self.tool_running_s is None else int(self.tool_running_s)
            ),
            "stream_events": self.events,
        }


@dataclass(frozen=True)
class Stop:
    """Why the harness ended a step from outside.

    ``kind`` is ``'no_progress'`` (the stream produced nothing for
    `Limits.no_progress_stop_s`), ``'tool_call'`` (one call was in flight that
    long) or ``'backstop'`` (the wall-clock limit).
    """

    kind: str
    reason: str
    quiet_s: float = 0.0
    elapsed_s: float = 0.0
    tool: ToolInFlight | None = None


def _summarize(tool_input: Any) -> str:
    """A tool call's input in one clipped line, for an alert a person reads."""
    text = ""
    if isinstance(tool_input, dict):
        for key in ("command", "file_path", "path", "pattern", "url", "description"):
            value = tool_input.get(key)
            if isinstance(value, str) and value.strip():
                text = value
                break
        else:
            try:
                text = json.dumps(tool_input, sort_keys=True)
            except (TypeError, ValueError):
                text = ""
    elif isinstance(tool_input, str):
        text = tool_input
    text = " ".join(text.split())
    if len(text) > TOOL_SUMMARY_CHARS:
        text = text[: TOOL_SUMMARY_CHARS - 3] + "..."
    return text


_PROMPT_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


def _tokens(raw: Any) -> tuple[int, int]:
    """(prompt, completion) from one ``usage`` object, by the rule `_usage` had.

    Prompt is input plus cache creation plus cache read, which is what
    `DelegateExecutor._usage` has always summed.
    """
    raw = raw if isinstance(raw, dict) else {}
    return (
        sum(int(raw.get(key) or 0) for key in _PROMPT_KEYS),
        int(raw.get("output_tokens") or 0),
    )


def usage_of_results(results: list[dict[str, Any]]) -> Usage:
    """A finished session's usage, from its ``result`` event or events.

    Tokens are summed across results, because each result's ``usage`` covers
    only the turns since the one before it (capture s4: 158 then 24 output
    tokens, against a cumulative ``modelUsage`` of 182). Cost and model are
    read off the last, where both are cumulative. With one result, which is
    every session that leaves no background job behind, this is exactly what
    `DelegateExecutor._usage` computed from the json report.
    """
    prompt = completion = 0
    for result in results:
        more_prompt, more_completion = _tokens(result.get("usage"))
        prompt += more_prompt
        completion += more_completion
    last = results[-1] if results else {}
    # ``modelUsage`` is keyed by model and often carries more than one: the
    # delegate bills internal work (titles, small subagents) to a cheaper
    # model alongside the one doing the task. Taking the first key reports
    # whichever the CLI happened to insert first (it reported haiku for an
    # opus run), so the step is attributed to the model that produced the
    # most output.
    by_model: dict[str, Any] = last.get("modelUsage") or {}
    model = max(
        by_model,
        key=lambda name: int((by_model[name] or {}).get("outputTokens") or 0),
        default="claude-delegate",
    )
    # A report with no total_cost_usd is unmetered (subscription): the
    # attempt's cost stays NULL per SCHEMA.md, never a fabricated $0. An
    # explicit 0.0 from the delegate is a reported figure and is kept.
    raw_cost = last.get("total_cost_usd")
    return Usage(
        prompt_tokens=prompt,
        completion_tokens=completion,
        cost_usd=float(raw_cost) if raw_cost is not None else None,
        model=model,
    )


class StreamState:
    """What one step's stream has said so far. Fed a line at a time.

    Every claim about the format below is from the spike note; the capture
    that shows it is named in brackets.

    - Any line is a sign of life and moves `last_event_at`.
    - ``assistant`` events arrive once per content block and repeat the
      message's ``usage`` as it stood when the message *started*, so their
      ``output_tokens`` is a floor (20 against a final 89) [s3]. With
      ``--include-partial-messages`` a ``stream_event`` of type
      ``message_delta`` carries the message's final usage, and summing those
      matched the ``result`` exactly (89 + 45 = 134) [s3]. Usage is therefore
      kept per message id, and a ``message_delta`` overwrites.
    - A ``tool_use`` block in an ``assistant`` event starts a tool call and a
      ``tool_result`` block in a ``user`` event ends it [s1]. Nothing arrives
      in between for a foreground command [s3: 9 s of silence].
    - A subagent's messages are forwarded with ``parent_tool_use_id`` set and
      their tokens are not in the ``result``'s ``usage`` [s8], so they are
      tracked for liveness and left out of the partial sum, which keeps a
      stopped step's count comparable with a finished one's.
    - There can be more than one ``result``. A session that leaves a
      background job running prints its result, stays alive, and prints
      another when the job ends; each ``usage`` covers the turns since the
      previous result while ``total_cost_usd`` and ``modelUsage`` are
      cumulative [s4].
    """

    def __init__(self, now: float) -> None:
        self.started_at = now
        self.last_event_at = now
        self.events = 0
        self.last_type = ""
        self.session_id: str | None = None
        self.in_flight: dict[str, ToolInFlight] = {}
        self.tool_calls = 0
        self.results: list[dict[str, Any]] = []
        self.head = ""
        # message id -> (model, usage); `_final` holds the ids a
        # ``message_delta`` has already settled.
        self._usage: dict[str, tuple[str, dict[str, Any]]] = {}
        self._final: set[str] = set()
        self._open_message: str | None = None

    # -- feeding -------------------------------------------------------------

    def feed(self, line: str, now: float) -> None:
        """Take one line of stdout. Never raises: a stream is read, not trusted."""
        if len(self.head) < _HEAD_CHARS:
            self.head += line[: _HEAD_CHARS - len(self.head)]
        text = line.strip()
        if not text:
            return
        self.last_event_at = now
        try:
            event = json.loads(text)
        except ValueError:
            return
        if not isinstance(event, dict):
            return
        self.events += 1
        try:
            self._take(event, now)
        except (AttributeError, KeyError, TypeError, ValueError):
            # A shape this did not expect. The line still counted as life, and
            # the final ``result`` is parsed by `_take`'s simplest branch.
            return

    def _take(self, event: dict[str, Any], now: float) -> None:
        kind = event.get("type")
        if kind is None and isinstance(event.get("result"), str):
            # One bare report object, which is what ``--output-format json``
            # prints and what a CLI that ignored the stream flag would print.
            kind = "result"
        self.last_type = str(kind or "")
        session = event.get("session_id")
        if isinstance(session, str) and session:
            self.session_id = session
        if kind == "result":
            self.results.append(event)
            self.in_flight.clear()
        elif kind == "assistant":
            message = event.get("message") or {}
            if event.get("parent_tool_use_id") is None:
                self._note_usage(message, final=False)
            for block in message.get("content") or ():
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    call_id = str(block.get("id") or "")
                    if call_id and call_id not in self.in_flight:
                        self.in_flight[call_id] = ToolInFlight(
                            id=call_id,
                            name=str(block.get("name") or "?"),
                            summary=_summarize(block.get("input")),
                            started_at=now,
                        )
        elif kind == "user":
            content = (event.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else ():
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    if self.in_flight.pop(str(block.get("tool_use_id") or ""), None):
                        self.tool_calls += 1
        elif kind == "stream_event" and event.get("parent_tool_use_id") is None:
            inner = event.get("event") or {}
            inner_kind = inner.get("type")
            if inner_kind == "message_start":
                message = inner.get("message") or {}
                self._open_message = str(message.get("id") or "") or None
                self._note_usage(message, final=False)
            elif inner_kind == "message_delta" and self._open_message:
                model, usage = self._usage.get(self._open_message, ("", {}))
                merged = {**usage, **(inner.get("usage") or {})}
                self._usage[self._open_message] = (model, merged)
                self._final.add(self._open_message)
            elif inner_kind == "message_stop":
                self._open_message = None

    def _note_usage(self, message: dict[str, Any], *, final: bool) -> None:
        message_id = str(message.get("id") or "")
        usage = message.get("usage")
        if not message_id or not isinstance(usage, dict):
            return
        if message_id in self._final and not final:
            return
        self._usage[message_id] = (str(message.get("model") or ""), usage)

    # -- reading -------------------------------------------------------------

    def quiet_s(self, now: float) -> float:
        return max(0.0, now - self.last_event_at)

    def oldest_tool(self, now: float) -> tuple[ToolInFlight, float] | None:
        """The longest-running call that is not a subagent hand-off, and its age."""
        own = [tool for tool in self.in_flight.values() if not tool.subagent]
        if not own:
            return None
        oldest = min(own, key=lambda tool: tool.started_at)
        return oldest, max(0.0, now - oldest.started_at)

    @property
    def text(self) -> str | None:
        """The step's answer: the last ``result``'s text, as the json format gave.

        ``--output-format json`` prints the last result when there are several
        (measured, capture s5: ``result_index`` 1), so this is what the step's
        text has always been.
        """
        if not self.results:
            return None
        text = self.results[-1].get("result")
        return text if isinstance(text, str) else None

    @property
    def turns(self) -> int:
        return sum(int(result.get("num_turns") or 0) for result in self.results)

    def reported_usage(self) -> Usage | None:
        """Usage as the CLI itself totalled it, or None if it never did."""
        if not self.results:
            return None
        return usage_of_results(self.results)

    def usage_so_far(self) -> Usage | None:
        """What the stream had shown when it was cut off, marked partial.

        None when no message reported any usage, which is the honest answer
        for a step stopped before its first reply and is written as NULL
        (SCHEMA.md §3, the first 2026-12-06 amendment). No cost: the CLI
        prices a session only in its ``result``.
        """
        if not self._usage:
            return None
        prompt = completion = 0
        output_by_model: dict[str, int] = {}
        for model, usage in self._usage.values():
            more_prompt, more_completion = _tokens(usage)
            prompt += more_prompt
            completion += more_completion
            output_by_model[model] = output_by_model.get(model, 0) + more_completion
        model = max(output_by_model, key=lambda name: output_by_model[name])
        return Usage(
            prompt_tokens=prompt,
            completion_tokens=completion,
            cost_usd=None,
            model=model or "claude-delegate",
            partial=True,
        )


@dataclass
class Supervised:
    """How one supervised process ended, and everything its stream said."""

    returncode: int
    state: StreamState
    stderr: str = ""
    stop: Stop | None = None
    # Processes killed by `reap_tree` after the step's own process was gone or
    # stopped: what the step left running.
    reaped: int = 0
    alerts: list[Liveness] = field(default_factory=list)

    @property
    def stdout(self) -> str:
        """The head of stdout: diagnostics, and the one-object fallback."""
        return self.state.head

    @classmethod
    def from_output(cls, returncode: int, stdout: str, stderr: str = "") -> Supervised:
        """A finished process's output, parsed as the live path would have.

        For a caller that already holds the whole of stdout: a test double
        standing in for the fork, most of all.
        """
        state = StreamState(0.0)
        for line in stdout.splitlines(keepends=True):
            state.feed(line, 0.0)
        return cls(returncode=returncode, state=state, stderr=stderr)


# --- the process tree --------------------------------------------------------


def _kill_exact(pid: int, started: int) -> bool:
    """SIGKILL the process that is ``pid`` *and* started at ``started``.

    The identity check and the signal have to be about the same process, and a
    bare ``os.kill`` cannot promise that: the pid could be recycled between
    the two. A pidfd can. It is opened first and names whatever holds the pid
    at that instant; the start time is read after, so a match means the
    descriptor names our process, and the signal goes to the descriptor. Where
    pidfds are unavailable the check and the kill are adjacent, and the window
    is the few microseconds between them.
    """
    if pid <= 1 or pid in (os.getpid(), os.getppid()):
        return False
    try:
        fd = os.pidfd_open(pid)
    except (AttributeError, OSError):
        fd = None
    try:
        if footprint.start_time(pid) != started:
            return False
        try:
            if fd is not None:
                signal.pidfd_send_signal(fd, signal.SIGKILL)
            else:
                os.kill(pid, signal.SIGKILL)
        except (AttributeError, OSError):
            return False
        return True
    finally:
        if fd is not None:
            os.close(fd)


def reap_tree(root_pid: int, members: dict[int, int]) -> int:
    """Kill everything the step started; return how many processes that was.

    ``members`` is what the sampler saw under the step's root while it ran
    (`footprint.TreeSampler.members`), pid -> start time. Called with the root
    either still alive or exited and **not yet reaped**, which is what makes
    its pid safe to descend from one last time: an unreaped child's pid cannot
    be reused.

    Nothing outside the step's own tree can be touched, and that is by
    construction, not by care. A process is killed only if it is in
    ``members`` or was found just now by descending from the root or from a
    member, and only if the process holding that pid still has the start time
    recorded when it was seen (`_kill_exact`). The harness's own pid and its
    parent's are refused outright.

    What this cannot reach, stated: a process that double-forked away from the
    tree and was never there at an instant the sampler looked
    (`footprint.SAMPLE_INTERVAL_S`), and anything the step asked somebody else
    to start (a systemd unit, a container). A cgroup per step would close the
    first; `docs/LATER.md` has it.
    """
    known = dict(members)
    known.pop(root_pid, None)
    killed: set[tuple[int, int]] = set()
    for _ in range(_REAP_ROUNDS):
        alive = {
            pid: st for pid, st in known.items() if footprint.start_time(pid) == st
        }
        # Whatever forked since the sampler's last look, or since the last round.
        for parent in (root_pid, *alive):
            for pid, started in footprint.descendants(parent).items():
                known.setdefault(pid, started)
                if known[pid] == started:
                    alive[pid] = started
        if not alive:
            break
        for pid, started in alive.items():
            if _kill_exact(pid, started):
                killed.add((pid, started))
        time.sleep(_REAP_PAUSE_S)
    return len(killed)


def _exited(pid: int) -> bool:
    """Whether our child has exited, **without reaping it**.

    ``WNOWAIT`` leaves the zombie in place. That matters twice over: the pid
    stays ours, so the process group it leads can still be signalled by number
    safely, and `reap_tree` can still descend from it.
    """
    try:
        info = os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
    except ChildProcessError:
        return True
    return info is not None


# --- the supervisor ----------------------------------------------------------


def _reader(stream: Any, sink: queue.Queue) -> None:
    try:
        for line in stream:
            sink.put(line)
    except (OSError, ValueError):
        pass
    finally:
        sink.put(None)


def _writer(stream: Any, text: str) -> None:
    try:
        stream.write(text)
        stream.close()
    except (OSError, ValueError):
        pass  # a child that exits without reading its prompt is its own answer


def _stderr_tail(stream: Any, into: list[str]) -> None:
    try:
        for line in stream:
            into.append(line)
            if sum(len(part) for part in into) > _STDERR_CHARS * 2:
                del into[: len(into) // 2]
    except (OSError, ValueError):
        pass


def _judge(state: StreamState, now: float, limits: Limits) -> Stop | None:
    """Whether the step has earned a stop. The only place that decides one."""
    elapsed = now - state.started_at
    quiet = state.quiet_s(now)
    flight = state.oldest_tool(now)
    if flight is not None and flight[1] >= limits.no_progress_stop_s:
        tool, age = flight
        return Stop(
            kind="tool_call",
            reason=(
                f"one tool call was in flight for {int(age)}s"
                f" (limit {int(limits.no_progress_stop_s)}s): {tool.describe()}"
            ),
            quiet_s=quiet,
            elapsed_s=elapsed,
            tool=tool,
        )
    if quiet >= limits.no_progress_stop_s:
        return Stop(
            kind="no_progress",
            reason=(
                f"no stream event for {int(quiet)}s"
                f" (limit {int(limits.no_progress_stop_s)}s)"
            ),
            quiet_s=quiet,
            elapsed_s=elapsed,
            tool=flight[0] if flight else None,
        )
    if elapsed >= limits.backstop_s:
        return Stop(
            kind="backstop",
            reason=(
                f"still running after {int(elapsed)}s, the wall-clock backstop"
                f" ({limits.backstop_s:g}s); its last stream event was"
                f" {int(quiet)}s earlier"
            ),
            quiet_s=quiet,
            elapsed_s=elapsed,
            tool=flight[0] if flight else None,
        )
    return None


class _Alerter:
    """Which alerts this step has already raised, so each is raised once.

    A tool call alerts once in its life. Silence alerts once per quiet
    stretch: the stretch is identified by the event count it began at, so the
    next event re-arms it.
    """

    def __init__(self, limits: Limits) -> None:
        self._limits = limits
        self._tools: set[str] = set()
        self._silent_at: int | None = None
        self.raised: list[Liveness] = []

    def check(self, state: StreamState, now: float) -> Liveness | None:
        limits = self._limits
        if len(self.raised) >= limits.max_alerts:
            return None
        quiet = state.quiet_s(now)
        flight = state.oldest_tool(now)
        signal_: Liveness | None = None
        if flight is not None:
            tool, age = flight
            if age >= limits.tool_call_alert_s and tool.id not in self._tools:
                self._tools.add(tool.id)
                signal_ = Liveness(
                    kind="tool_call",
                    quiet_s=quiet,
                    threshold_s=limits.tool_call_alert_s,
                    tool=tool,
                    tool_running_s=age,
                    events=state.events,
                )
        elif quiet >= limits.silence_alert_s and self._silent_at != state.events:
            self._silent_at = state.events
            signal_ = Liveness(
                kind="silence",
                quiet_s=quiet,
                threshold_s=limits.silence_alert_s,
                events=state.events,
            )
        if signal_ is not None:
            self.raised.append(signal_)
        return signal_


def run_supervised(
    argv: list[str],
    *,
    sampler: footprint.TreeSampler,
    input: str | None = None,  # noqa: A002 - mirrors subprocess.run's name
    cwd: object = None,
    env: object = None,
    limits: Limits | None = None,
    on_liveness: Callable[[Liveness], None] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> Supervised:
    """Run one delegate step to its end, watching its stream as it goes.

    Returns when the process has exited or been stopped **and everything it
    started is dead**. Raises only ``OSError``, from a fork that failed;
    every other ending is a `Supervised`.

    ``on_liveness`` is called on the calling thread, which is the thread that
    owns the caller's database connection, and is the whole reason the loop
    below runs here and only the pipe reads run on threads. Whatever it raises
    is swallowed: a watcher never decides anything, and an alert that could
    not be recorded must not become the thing that ends the step.

    ``sampler`` is the caller's, as it is for `footprint.run_watched`, so what
    it measured survives every way out of here.
    """
    limits = limits or Limits()
    proc = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=cwd,
        env=env,
        # Its own process group, so what the CLI keeps beside itself (helper
        # processes, MCP servers) can be signalled as one. Not sufficient by
        # itself, since tool commands leave the group; see `reap_tree`.
        process_group=0,
    )
    lines: queue.Queue = queue.Queue()
    stderr_parts: list[str] = []
    threads = [
        threading.Thread(target=_reader, args=(proc.stdout, lines), daemon=True),
        threading.Thread(
            target=_stderr_tail, args=(proc.stderr, stderr_parts), daemon=True
        ),
        threading.Thread(target=_writer, args=(proc.stdin, input or ""), daemon=True),
    ]
    state = StreamState(clock())
    alerter = _Alerter(limits)
    stop: Stop | None = None
    reaped = 0
    try:
        sampler.start(proc.pid)
        for thread in threads:
            thread.start()
        eof = False
        stop_sent_at = 0.0
        while True:
            line: str | None = ""
            if eof:
                # stdout is closed; all that is left to wait for is the exit.
                if _exited(proc.pid):
                    break
                time.sleep(min(limits.poll_s, 0.05))
            else:
                try:
                    line = lines.get(timeout=limits.poll_s)
                except queue.Empty:
                    # Quiet. If the process is gone and stdout is still open,
                    # something it started is holding the pipe: leave, and
                    # `reap_tree` below closes it by killing the holder.
                    if _exited(proc.pid):
                        break
            now = clock()
            if line is None:
                eof = True
                continue
            if line:
                state.feed(line, now)
            if stop is not None:
                # SIGTERM has been sent. Keep reading, so anything the CLI
                # says on its way out is parsed, until it exits or the grace
                # runs out; the kill is the `finally`'s.
                if now - stop_sent_at >= limits.stop_grace_s:
                    break
                continue
            stop = _judge(state, now, limits)
            if stop is not None:
                stop_sent_at = now
                try:
                    os.kill(proc.pid, signal.SIGTERM)
                except OSError:
                    pass
                continue
            alert = alerter.check(state, now)
            if alert is not None and on_liveness is not None:
                try:
                    on_liveness(alert)
                except Exception:  # noqa: BLE001 - a watcher never decides anything
                    pass
    finally:
        # Reached on every way out, an interrupt on its way up included, so a
        # step's processes never outlive the harness that started them.
        sampler.stop()
        members = dict(getattr(sampler, "members", {}))
        # The root has not been reaped, so its pid, and the group it leads,
        # are still ours to name.
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            reaped = reap_tree(proc.pid, members)
        except Exception:  # noqa: BLE001 - cleanup must not replace the result
            reaped = 0
        proc.wait()
        streams = (proc.stdout, proc.stderr, proc.stdin)  # in `threads` order
        for thread, stream in zip(threads, streams, strict=True):
            thread.join(timeout=2.0)
            # A pipe is closed only once its thread has let go of it. If the
            # thread is still blocked, something that got away from the reap
            # is holding the other end, and closing a buffered stream out
            # from under a blocked read waits on that read: the harness would
            # hang on the one process it failed to kill. Left alone, the
            # daemon thread ends when the holder does and costs a descriptor
            # until then.
            if stream is not None and not thread.is_alive():
                try:
                    stream.close()
                except (OSError, ValueError):
                    pass
    # Lines that arrived while the group was being killed.
    while True:
        try:
            line = lines.get_nowait()
        except queue.Empty:
            break
        if line:
            state.feed(line, clock())
    return Supervised(
        returncode=proc.returncode,
        state=state,
        stderr="".join(stderr_parts)[-_STDERR_CHARS:],
        stop=stop,
        reaped=reaped,
        alerts=list(alerter.raised),
    )
