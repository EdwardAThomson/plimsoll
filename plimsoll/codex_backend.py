"""`codex exec` as a second delegate route: a CLI on a subscription (SPEC.md §16).

The same *shape* as the ``claude -p`` route and not the same flags. Everything
below was read off the installed binary's own ``--help`` (``codex-cli 0.130.0``)
rather than assumed by analogy, because the two CLIs agree on almost nothing:
Codex has no ``-p``, no ``--output-format json``, no ``--permission-mode``, no
``--tools``, and no ``--resume <id>``. It has an ``exec`` subcommand, ``--json``
for a JSONL *event stream*, ``-s/--sandbox`` with three named policies, and
``exec resume <SESSION_ID>``.

The invocation, and why each flag is there::

    codex exec --json -o <file> -C <worktree> -m <model>
               -s workspace-write -c approval_policy="never" --skip-git-repo-check

- ``exec`` is the non-interactive subcommand; the prompt arrives on stdin.
- ``-o/--output-last-message <FILE>`` writes the agent's final message to a
  file. **The step's text comes from there, not from the event stream.** That
  is deliberate: the file's contract is one line of ``--help`` and cannot drift,
  while the JSONL event vocabulary is a richer surface that a CLI release can
  extend. So the thing the harness cannot do without is taken from the narrow
  channel, and the event stream is read only for usage and the session id,
  both of which degrade to "not reported" without failing the step.
- ``-C/--cd`` sets the agent's working root. ``cwd=`` alone is not enough:
  Codex resolves its workspace from this flag, and a step that ran in the run
  root while believing it was in the worktree would write into the wrong tree.
- ``-s workspace-write`` plus ``-c approval_policy="never"`` is the
  non-interactive pair. It is **not** ``--dangerously-bypass-approvals-and-
  sandbox``, which is the literal analogue of the Claude route's
  ``--permission-mode bypassPermissions`` and which also disables the sandbox.
  A headless session has nobody to approve anything, so the approval gate has
  to go either way (§16 concedes exactly that); the sandbox does not have to go
  with it, and keeping it means this route's shell commands are confined to the
  workspace by the CLI as well as by the worktree. That is a *stronger* envelope
  than the Claude delegate has, and it is the one place these two routes are not
  equivalent.
- ``--skip-git-repo-check`` is off: every tree a step runs in is a git worktree,
  and a run root that is somehow not a repo should fail loudly rather than have
  the agent edit an untracked directory.
- On hosts that block unprivileged user namespaces (Ubuntu's
  ``kernel.apparmor_restrict_unprivileged_userns``), codex's own bundled
  bwrap cannot start under ``-s workspace-write`` at all. ``_userns_launch_prefix``
  detects that and falls back to running codex inside a pre-mapped namespace
  with ``--dangerously-bypass-approvals-and-sandbox`` instead: the weaker
  envelope this docstring otherwise argues against, applied only where the
  stronger one cannot run. ``-s read-only`` (COMMIT) is unaffected and never
  takes this path.

**COMMIT still gets no tools**, by a different mechanism. ``step_tools``'
declaration that a step with an empty tool tuple gets none crosses into the
Claude CLI's vocabulary as ``--tools ""``; Codex has no tool-set flag, so it
crosses here as ``-s read-only``, which is the same statement made about the
filesystem instead of about the tool list: the COMMIT step runs in the run root
after the receipt gate has passed, and a session that can still mutate that tree
would invalidate the verify it is reporting on. Read from ``STEP_TOOLS`` at call
time (`step_tools.codex_sandbox_argv`), so the table stays the one authority.

**Session scoping** matches the Claude route, and is read from the same
declaration rather than restated here: the *work phase* steps of one attempt
share a session (``exec resume <SESSION_ID>``), PREPARE always starts fresh so
a new item or a retry never resumes a stale session, and **COMMIT starts fresh
too**. That last one is measured on the Claude route and applied on both,
because the thing measured is not a fact about either CLI: re-establishing an
item's whole transcript to write two sentences of prose cost 37% of a run's
bill for 1.8% of its output. `step_tools.CONTINUES_SESSION` carries the numbers
and the argument; `codex_argv` still takes a session id and knows nothing about
steps, so the decision is made where the step is known, in `CodexExecutor`.

**Verified against a live call on 2026-08-05, not before.** Building this
route cost no tokens and sent nothing to a network service, which was the
instruction. The argv is verified against ``--help`` by test; the JSONL parse
is verified against recorded fixtures written from the event names the
shipped binary contains (``thread.started``, ``turn.started``, ``item.*``,
``turn.completed``, ``turn.failed``, with ``input_tokens`` /
``cached_input_tokens`` / ``output_tokens``). What no test here can establish
is that a real ``codex exec`` emits those names in those shapes;
``scripts/smoke_codex.sh`` is the operator's one-command discharge of that,
and it has been run: it took the three fixes this module's docstring
describes above (the model move, the schema rewrite, the userns fallback) and
then passed. LATER.md's "what the four routes do and do not guarantee" holds
the discharge note; a binary or vendor update reopens the question, and
rerunning the smoke is what closes it again.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from plimsoll import safety, step_tools, structured
from plimsoll.loop import StepPayload, StepResult
from plimsoll.turn import Response, Usage

__all__ = [
    "CODEX_STEP_TIMEOUT_S",
    "CodexBackend",
    "CodexBackendError",
    "CodexExecutor",
    "DEFAULT_MODEL",
    "codex_argv",
    "parse_events",
]

DEFAULT_MODEL = "gpt-5.5"

# A delegate step is a whole agent session, not one API turn. Same figure and
# same argument as `executor.DELEGATE_STEP_TIMEOUT_S`: an hour is the "something
# is wedged" line, not a latency expectation.
CODEX_STEP_TIMEOUT_S = 3600.0

# The approval policy for a headless run, in the CLI's own words: the shipped
# binary's deprecation notice for `on-failure` says "Use `on-request` for
# interactive approvals or `never` for non-interactive runs."
_APPROVAL_NEVER = ("-c", 'approval_policy="never"')

# Cached result of the user-namespace probe (None = not yet probed).
_userns_prefix_cache: list[str] | None = None


def _userns_launch_prefix() -> list[str]:
    """An ``unshare`` prefix that runs codex inside an identity-mapped user
    namespace, or ``[]`` when that is not needed or not possible.

    ``-s workspace-write`` sandboxes model shell commands with a *bundled*
    bubblewrap, which must create an unprivileged user namespace. Ubuntu
    23.10+ (and similar hardened hosts) block that via
    ``kernel.apparmor_restrict_unprivileged_userns``, so codex's own sandbox
    fails outright (``bwrap: loopback: Failed RTM_NEWADDR``) before a single
    step runs. ``-s read-only`` does not hit this (no network namespace to
    set up), so this is only ever needed for write-capable steps.

    When we detect the block *and* the setuid ``newuidmap``/``newgidmap``
    helpers are installed, we pre-create a mapped namespace ourselves (the
    helpers are allowed to write the uid_map) and run codex inside it with
    its own sandbox disabled via ``--dangerously-bypass-approvals-and-
    sandbox``: the outer namespace is the sandbox instead. This is the same
    trade the module docstring argues against making the *default*: it is a
    weaker envelope than ``-s workspace-write``, applied only where that
    stronger one cannot start at all, and ported from the workaround in the
    sibling ``llm-backends`` project (``codex_interface.py``).

    The map is identity-only (uid/gid -> themselves) so codex still runs as
    the real user and can read its own ``~/.codex`` credentials.

    Returns ``[]`` on non-Linux, when the helpers are missing, or when
    unprivileged userns mapping is not restricted (there codex's own sandbox
    works and is tighter, so it is left alone).
    """
    global _userns_prefix_cache
    if _userns_prefix_cache is not None:
        return _userns_prefix_cache

    prefix: list[str] = []
    if sys.platform == "linux" and all(
        shutil.which(b) for b in ("unshare", "newuidmap", "newgidmap")
    ):
        try:
            # Helper-less direct map: succeeds iff unprivileged userns mapping
            # is allowed -> codex's bundled bwrap will also work, so don't wrap.
            subprocess.run(
                ["unshare", "--user", "--map-root-user", "true"],
                capture_output=True,
                timeout=10,
                check=True,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
            # Mapping is restricted; route codex through the setuid-helper path.
            uid, gid = os.getuid(), os.getgid()
            prefix = [
                "unshare",
                "--user",
                f"--map-users={uid}:{uid}:1",
                f"--map-groups={gid}:{gid}:1",
                "--",
            ]

    _userns_prefix_cache = prefix
    return prefix


class CodexBackendError(Exception):
    """The CLI failed, or its reply carried no usable ``emit_*`` call."""


@dataclass(frozen=True)
class CodexUsage:
    """What one ``turn.completed`` reported, before it becomes a `Usage`."""

    input_tokens: int
    cached_input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class CodexRun:
    """Everything one ``codex exec --json`` invocation told us.

    ``text`` is from ``--output-last-message``, so it survives an event stream
    this parser does not recognise. ``failed`` carries a ``turn.failed``
    message, which is the CLI saying the turn ended badly at a zero exit.
    """

    text: str
    session_id: str | None
    usage: CodexUsage | None
    failed: str | None


def codex_argv(
    codex_bin: str,
    *,
    model: str,
    cwd: Path | str,
    last_message_path: Path | str,
    session_id: str | None = None,
    sandbox: str = "workspace-write",
    output_schema_path: Path | str | None = None,
    unsandboxed: bool = False,
) -> list[str]:
    """The invocation, built from flags the installed CLI documents.

    Returned rather than inlined so a test can assert the argv against
    ``codex exec --help`` without running anything: an unknown flag on this CLI
    is a non-zero exit and a recorded step failure, which is the right way
    round, but it is a whole session's latency to discover.

    ``unsandboxed=True`` swaps ``-s <sandbox> -c approval_policy="never"`` for
    ``--dangerously-bypass-approvals-and-sandbox`` and drops ``sandbox``
    entirely. That is only ever passed by a caller that already established
    codex's own sandbox cannot start on this host (see
    ``_userns_launch_prefix``); it is never the default.
    """
    argv = [codex_bin, "exec"]
    if session_id:
        # `codex exec resume <SESSION_ID>`: the id is positional and comes
        # straight after the subcommand.
        argv += ["resume", session_id]
    argv += [
        "--json",
        "--output-last-message",
        str(last_message_path),
        "--cd",
        str(cwd),
        "--model",
        model,
    ]
    if unsandboxed:
        argv.append("--dangerously-bypass-approvals-and-sandbox")
    else:
        argv += ["--sandbox", sandbox, *_APPROVAL_NEVER]
    if output_schema_path is not None:
        # `--output-schema <FILE>`: a JSON Schema describing the final
        # response shape. A stronger channel than asking in prose for one JSON
        # object, and still not a tool call, so the harness validates the reply
        # against the same schema either way (`structured.synthesize`).
        argv += ["--output-schema", str(output_schema_path)]
    # The prompt arrives on stdin, and this says so explicitly rather than
    # relying on it being inferred from the absence of a positional. The two
    # subcommands document that differently: `codex exec`'s help says the
    # prompt is read from stdin "if not provided as an argument (or if `-` is
    # used)", while `codex exec resume`'s says only "If `-` is used, read from
    # stdin". Passing `-` is the form both of them document, so the resume
    # path does not depend on an inference only the other one states.
    argv.append("-")
    return argv


def _strict_output_schema(schema: Any) -> Any:
    """``schema``, deep-copied, with ``additionalProperties: false`` set on
    every object node that lacks it.

    OpenAI's structured-output validation (what ``--output-schema`` compiles
    to under the hood) now rejects any object schema that omits this as a 400
    before the turn starts, rather than defaulting it closed. None of this
    project's tool schemas set it, because nothing required it when they were
    written, so every ``CodexBackend.complete`` call would 400 without this.
    """
    if isinstance(schema, dict):
        result = {key: _strict_output_schema(value) for key, value in schema.items()}
        if result.get("type") == "object":
            result.setdefault("additionalProperties", False)
        return result
    if isinstance(schema, list):
        return [_strict_output_schema(item) for item in schema]
    return schema


def parse_events(stdout: str) -> CodexRun:
    """Read ``codex exec --json``'s JSONL stream for usage and the session id.

    Tolerant by construction. Every line that is not JSON is skipped, every
    event type this does not know is ignored, and a stream that yields nothing
    still returns a `CodexRun`, because the step's *text* comes from
    ``--output-last-message`` and does not depend on any of this. The worst a
    changed event vocabulary can do is leave usage unreported, which SCHEMA.md
    already renders as UNMETERED rather than as zero.

    ``turn.failed`` is the exception: the CLI reporting a failed turn at exit
    zero is the one thing in this stream the harness must not ignore, because
    the alternative is a step that silently did nothing being recorded as a
    step that ran.
    """
    session_id: str | None = None
    usage: CodexUsage | None = None
    failed: str | None = None
    text_parts: list[str] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "thread.started":
            candidate = event.get("thread_id") or event.get("id")
            if isinstance(candidate, str) and candidate:
                session_id = candidate
        elif kind == "turn.completed":
            raw = event.get("usage") or {}
            usage = CodexUsage(
                input_tokens=int(raw.get("input_tokens") or 0),
                cached_input_tokens=int(raw.get("cached_input_tokens") or 0),
                output_tokens=int(raw.get("output_tokens") or 0),
            )
        elif kind == "turn.failed":
            error = event.get("error") or {}
            failed = str(
                error.get("message") if isinstance(error, dict) else error
            )
        elif kind == "item.completed":
            item = event.get("item") or {}
            if isinstance(item, dict) and item.get("type") == "agent_message":
                text = item.get("text")
                if isinstance(text, str) and text.strip():
                    text_parts.append(text)
    return CodexRun(
        text="\n".join(text_parts),
        session_id=session_id,
        usage=usage,
        failed=failed,
    )


def _usage(run: CodexRun, model: str) -> Usage:
    """One `Usage` from a Codex run.

    ``cost_usd`` is always ``None``: this is a subscription route, so the
    dollars are notional and SCHEMA.md's rule is that NULL is honest where 0.0
    is a lie. ``unpriced_model`` stays False for the same reason: that marker
    means "a *metering* backend missed its price table", and this backend never
    meters.

    Cached input tokens are added to the prompt count, matching what
    `DelegateExecutor._usage` does with the Claude CLI's cache fields: they
    were sent and they were read.
    """
    if run.usage is None:
        return Usage(prompt_tokens=0, completion_tokens=0, cost_usd=None, model=model)
    return Usage(
        prompt_tokens=run.usage.input_tokens + run.usage.cached_input_tokens,
        completion_tokens=run.usage.output_tokens,
        cost_usd=None,
        model=model,
    )


@dataclass(frozen=True)
class CodexExecutor:
    """`codex exec` behind the Executor seam: the delegate owns the tool loop.

    Failure is an answer, never a crash. A non-zero exit, a timeout, a missing
    binary or an empty final message returns a `StepResult` recording it, and
    the harness-side verify (which runs outside the delegate regardless, §16 P1)
    then fails the item into the ordinary state machine.
    """

    codex_bin: str = "codex"
    model: str = DEFAULT_MODEL
    timeout: float = CODEX_STEP_TIMEOUT_S
    # Per-step model overrides (`tiering.ModelPlan.as_mapping()`). Empty means
    # every step uses ``model``, which is the behaviour before tiering existed.
    step_models: Mapping[str, str] = field(default_factory=dict)
    # item_id -> the session to resume; mutated in place (a frozen dataclass
    # pins the binding, not the dict's contents).
    sessions: dict[str, str] = field(default_factory=dict)

    def model_for(self, step: str) -> str:
        """The model this step runs on: the tier if one is set, else the run's."""
        return self.step_models.get(step) or self.model

    def run_step(
        self, item_id: str, worktree: Path, payload: StepPayload
    ) -> StepResult:
        if payload.step == "PREPARE":
            # Every attempt begins at PREPARE: resume only within an attempt,
            # never across attempts or items.
            self.sessions.pop(item_id, None)
        model = self.model_for(payload.step)
        sandbox = step_tools.codex_sandbox_for(payload.step)
        # Only workspace-write's bundled bwrap needs a network namespace;
        # read-only (COMMIT) already works on hardened hosts, so it never
        # takes the weaker envelope.
        userns_prefix = _userns_launch_prefix() if sandbox == "workspace-write" else []
        with tempfile.TemporaryDirectory(prefix="plimsoll-codex-") as scratch:
            last_message = Path(scratch) / "last-message.txt"
            argv = codex_argv(
                self.codex_bin,
                model=model,
                cwd=worktree,
                last_message_path=last_message,
                # The step decides whether the id this executor holds is one it
                # may continue (`step_tools.session_to_resume`, the same
                # declaration the Claude route reads). ``None`` drops the
                # positional ``resume <SESSION_ID>`` from the argv entirely.
                session_id=step_tools.session_to_resume(
                    payload.step, self.sessions.get(item_id)
                ),
                sandbox=sandbox,
                unsandboxed=bool(userns_prefix),
            )
            try:
                proc = subprocess.run(
                    [*userns_prefix, *argv],
                    cwd=worktree,
                    input=payload.render(),
                    env=safety.delegate_env(),
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                )
            except subprocess.TimeoutExpired:
                return _failure(f"timed out after {self.timeout:g}s", payload.step)
            except OSError as exc:
                return _failure(
                    f"could not start {self.codex_bin!r}: {exc}", payload.step
                )
            if proc.returncode != 0:
                detail = (proc.stderr or proc.stdout).strip()
                return _failure(
                    f"exited {proc.returncode}: {detail[:1000]}", payload.step
                )
            run = parse_events(proc.stdout or "")
            text = ""
            if last_message.exists():
                text = last_message.read_text(encoding="utf-8", errors="replace")
        if run.failed:
            return _failure(f"turn failed: {run.failed[:1000]}", payload.step)
        if not text.strip():
            # The event stream's agent messages are the fallback, not the
            # source: if `--output-last-message` wrote nothing we would rather
            # report what the stream carried than call a mute session a step.
            text = run.text
        if not text.strip():
            return _failure("session produced no final message", payload.step)
        if run.session_id:
            self.sessions[item_id] = run.session_id
        return StepResult(
            text=text,
            # No per-turn count is reported the way `claude -p` reports
            # num_turns; the real per-step bounds are conceded to the delegate
            # either way (§16), and inventing a number would make two routes
            # look comparable on an axis one of them does not measure.
            tool_calls=0,
            requeries=0,
            transport_retries=0,
            usages=(_usage(run, model),),
            step=payload.step,
        )


def _failure(reason: str, step: str) -> StepResult:
    return StepResult(
        text=f"codex step failed: {reason}",
        tool_calls=0,
        requeries=0,
        transport_retries=0,
        usages=(),
        step=step,
        # `step.StepResult.failed`: no answer of the step's own, as a fact.
        failed=True,
    )


@dataclass
class CodexBackend:
    """`Backend` for single-tool structured emission via ``codex exec``.

    The Codex twin of `DelegateBackend`, and it exists for the same reason:
    INTERPRET, PLAN and growth validate a *tool call*, so a delegate route that
    could only run steps could build items and never produce the checklist that
    gives it items to build.

    Two things it does that the Claude route cannot. It hands the CLI
    ``--output-schema``, so the schema constrains the reply at the source
    rather than only in the prompt; and it runs ``-s read-only``, because a
    call that is supposed to emit one JSON object has no business writing to
    the tree. Neither replaces `structured.synthesize`: the harness validates
    the reply against the same schema before a `ToolCall` exists, because a
    channel that says it constrains output is still a channel this side does
    not control.
    """

    codex_bin: str = "codex"
    model: str = DEFAULT_MODEL
    cwd: Path | None = None
    timeout: float = CODEX_STEP_TIMEOUT_S

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None
    ) -> Response:
        if not tools:
            raise CodexBackendError("this backend emits tool calls only")
        if len(tools) != 1:
            raise CodexBackendError(f"expected exactly 1 tool, got {len(tools)}")
        tool = tools[0]
        prompt = structured.render_prompt(messages, tool)
        first_run = self._ask(prompt, tool)
        try:
            call = structured.synthesize(tool, first_run.text, call_id="codex-1")
        except structured.MalformedStructuredReply as first_exc:
            second = self._ask(prompt + structured.requery_suffix(first_exc), tool)
            try:
                call = structured.synthesize(tool, second.text, call_id="codex-1")
            except structured.MalformedStructuredReply as exc:
                path = self._record(tool["name"], first_run, second)
                raise CodexBackendError(
                    f"no usable {tool['name']} arguments after one requery"
                    f" ({exc}; replies of {len(first_run.text)} and"
                    f" {len(second.text)} chars, both on record at {path})"
                ) from exc
            return Response(
                text="",
                tool_calls=(call,),
                finish_reason="tool_calls",
                usage=_add(
                    _usage(first_run, self.model), _usage(second, self.model)
                ),
            )
        return Response(
            text="",
            tool_calls=(call,),
            finish_reason="tool_calls",
            usage=_usage(first_run, self.model),
        )

    def _ask(self, prompt: str, tool: dict[str, Any]) -> CodexRun:
        """One ``codex exec`` call, returning what it reported."""
        root = Path(self.cwd) if self.cwd is not None else Path.cwd()
        with tempfile.TemporaryDirectory(prefix="plimsoll-codex-") as scratch:
            last_message = Path(scratch) / "last-message.txt"
            schema_path = Path(scratch) / "schema.json"
            schema_path.write_text(
                json.dumps(
                    _strict_output_schema(tool.get("input_schema") or {"type": "object"})
                ),
                encoding="utf-8",
            )
            argv = codex_argv(
                self.codex_bin,
                model=self.model,
                cwd=root,
                last_message_path=last_message,
                sandbox="read-only",
                output_schema_path=schema_path,
            )
            try:
                proc = subprocess.run(
                    argv,
                    cwd=root,
                    input=prompt,
                    env=safety.delegate_env(),
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                )
            except subprocess.TimeoutExpired as exc:
                raise CodexBackendError(
                    f"timed out after {self.timeout:g}s"
                ) from exc
            except OSError as exc:
                raise CodexBackendError(
                    f"could not start {self.codex_bin!r}: {exc}"
                ) from exc
            if proc.returncode != 0:
                raise CodexBackendError(
                    f"{self.codex_bin} exited {proc.returncode}:"
                    f" {(proc.stderr or '').strip()[:400]}"
                )
            run = parse_events(proc.stdout or "")
            text = ""
            if last_message.exists():
                text = last_message.read_text(encoding="utf-8", errors="replace")
        if run.failed:
            raise CodexBackendError(f"turn failed: {run.failed[:400]}")
        return CodexRun(
            text=text or run.text,
            session_id=run.session_id,
            usage=run.usage,
            failed=None,
        )

    def _record(self, tool_name: str, first: CodexRun, second: CodexRun) -> Path:
        """Both unusable replies to a file, for the reason `DelegateBackend`
        keeps its own: a raise that discards the reply destroys the only
        artifact that says whether the model refused, wrapped it in prose, or
        ran out of room mid-object."""
        root = Path(self.cwd) if self.cwd is not None else Path.cwd()
        target = root / ".plimsoll" / f"codex-raw-{tool_name}.txt"
        target.parent.mkdir(parents=True, exist_ok=True)
        blocks = [
            f"===== {label}: session={run.session_id!r} usage={run.usage!r} =====\n"
            f"{run.text}"
            for label, run in (("first", first), ("requery", second))
        ]
        target.write_text("\n\n".join(blocks), encoding="utf-8")
        return target


def _add(first: Usage, second: Usage) -> Usage:
    """Sum two calls' usage, keeping NULL cost null rather than zero (1b-15)."""
    costs = [u.cost_usd for u in (first, second) if u.cost_usd is not None]
    return Usage(
        prompt_tokens=first.prompt_tokens + second.prompt_tokens,
        completion_tokens=first.completion_tokens + second.completion_tokens,
        cost_usd=sum(costs) if costs else None,
        model=second.model,
    )
