"""Delegate smoke (core-plan-1b item 1b-3): one real ``claude -p`` step.

One ``DelegateExecutor.run_step`` in a scratch git worktree, whose prompt asks
for a single sentinel file. The harness checks the tree itself — the delegate's
self-report is never the arbiter (SPEC.md §16 P1) — and requires parsed usage.
This discharges what 1a item 6 could not: no API key, subscription only.

Exit-code contract (core-plan): 0 pass, 2 preconditions unmet (``claude``
absent or unauthenticated — nothing asserted), 1 fail. Run via
``scripts/smoke_delegate.sh``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SENTINEL = "delegate-smoke: this exact line was demanded by the harness"

# Substrings (lowercased) that mark a delegate failure as "not logged in"
# rather than "broken" — preconditions unmet, exit 2.
_AUTH_MARKERS = ("login", "log in", "authenticat", "unauthorized", "invalid api key", "oauth")

_DISCHARGE = (
    "Discharge with: run `claude` interactively once to log in, "
    "then re-run scripts/smoke_delegate.sh"
)


def _git(root: Path, env: dict[str, str], *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=smoke", "-c", "user.email=smoke@localhost", *args],
        cwd=root,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )


def main() -> int:
    claude_bin = os.environ.get("SMOKE_CLAUDE_BIN", "claude")
    if shutil.which(claude_bin) is None:
        print(
            f"smoke_delegate: no {claude_bin!r} binary on PATH - nothing asserted.\n"
            "Discharge with: install the Claude CLI, then re-run "
            "scripts/smoke_delegate.sh"
        )
        return 2

    from plimsoll import safety
    from plimsoll.executor import DelegateExecutor
    from plimsoll.loop import PinnedContext, StepPayload

    with tempfile.TemporaryDirectory(prefix="smoke-delegate-") as tmp:
        root = Path(tmp)
        env = safety.delegate_env()
        _git(root, env, "init", "--quiet")
        (root / "README.md").write_text("Scratch repo for the delegate smoke.\n")
        _git(root, env, "add", "README.md")
        _git(root, env, "commit", "--quiet", "-m", "seed")

        payload = StepPayload(
            step="EXECUTE",
            pinned=PinnedContext(
                goal=(
                    "Delegate smoke: prove one claude -p step can edit a file "
                    "in this worktree."
                ),
                item_id="smoke-delegate",
                statement=(
                    "Create a file named smoke.txt in the repository root "
                    f"containing exactly this single line:\n{SENTINEL}\n"
                    "Do not create any other files and do not commit."
                ),
                state="in_progress",
                verify_commands=("cat smoke.txt",),
                blocked=(),
            ),
            carry="One-shot smoke step: write the file, then reply done.",
        )
        executor = DelegateExecutor(claude_bin=claude_bin, timeout=600.0)
        result = executor.run_step("smoke-delegate", root, payload)

        # A stop is its own kind of result since 2026-12-06 (`StepResult.stopped`)
        # and does not start with the failure prefix; for a smoke test it is a
        # failure like any other, so it takes the same exit.
        if result.stopped is not None or result.text.startswith("delegate step failed"):
            lowered = result.text.lower()
            if any(marker in lowered for marker in _AUTH_MARKERS):
                print(
                    "smoke_delegate: claude present but not authenticated - "
                    f"nothing asserted.\n{_DISCHARGE}\n"
                    f"evidence: {result.text[:500]}"
                )
                return 2
            print(f"smoke_delegate: FAIL - {result.text[:1000]}")
            return 1

        problems: list[str] = []
        target = root / "smoke.txt"
        if not target.is_file():
            problems.append(
                f"smoke.txt was not created (delegate said: {result.text[:300]!r})"
            )
        elif target.read_text().strip() != SENTINEL:
            problems.append(
                f"smoke.txt content mismatch: {target.read_text()[:300]!r}"
            )
        if not result.usages:
            problems.append("no usage parsed from the delegate report")
        else:
            usage = result.usages[0]
            if usage.prompt_tokens <= 0 or usage.completion_tokens <= 0:
                problems.append(
                    "expected nonzero token counts, got "
                    f"prompt={usage.prompt_tokens} "
                    f"completion={usage.completion_tokens}"
                )
        if problems:
            for problem in problems:
                print(f"smoke_delegate: FAIL - {problem}")
            return 1

        usage = result.usages[0]
        # cost_usd may legitimately be 0 on a subscription, or None when the
        # delegate reported no figure at all — report, never assert.
        cost = "unmetered" if usage.cost_usd is None else f"{usage.cost_usd:.6f}"
        print(
            f"smoke_delegate: PASS - sentinel landed via {usage.model}; "
            f"usage prompt={usage.prompt_tokens} "
            f"completion={usage.completion_tokens} "
            f"cost_usd={cost} tool_turns={result.tool_calls}"
        )
        return 0


if __name__ == "__main__":
    sys.exit(main())
