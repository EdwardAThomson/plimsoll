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
this; its walls are the worktree, ``safety.delegate_env`` and the harness-side
verify.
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
}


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
