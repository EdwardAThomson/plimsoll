"""Codex route smoke: one real ``codex exec`` step, and the event stream read.

The Codex route was built without a live call. The flags come from
``codex exec --help`` and the JSONL parse from recorded fixtures, so this is
the only thing that can discharge what those cannot establish: that a real
``codex exec --json`` emits the event names this harness reads, and that
``--output-last-message`` lands where the step expects it.

Two assertions, and they are the two unverified claims:

1. the step edited the worktree (the harness checks the tree itself; the
   delegate's self-report is never the arbiter, SPEC.md §16 P1);
2. ``turn.completed`` carried usage this harness could parse, and
   ``thread.started`` carried a session id, so per-item session scoping and
   token accounting are real rather than assumed.

The second is reported as a **warning, not a failure**, when the tree edit
succeeded. That split is deliberate: a Codex release that renames an event
leaves the route working and its accounting blind, which is a different
severity from a route that cannot edit a file, and collapsing the two would
make an operator treat a bookkeeping regression as an outage.

Exit codes, the project's contract: 0 pass, 2 preconditions unmet (``codex``
absent or not logged in, so nothing is asserted), 1 fail. Run via
``scripts/smoke_codex.sh``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SENTINEL = "codex-smoke: this exact line was demanded by the harness"

_AUTH_MARKERS = (
    "login",
    "log in",
    "authenticat",
    "unauthorized",
    "invalid api key",
    "not signed in",
    "credential",
)

_DISCHARGE = (
    "Discharge with: `codex login` once, then re-run scripts/smoke_codex.sh"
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
    codex_bin = os.environ.get("SMOKE_CODEX_BIN", "codex")
    if shutil.which(codex_bin) is None:
        print(
            f"smoke_codex: no {codex_bin!r} binary on PATH - nothing asserted.\n"
            "Discharge with: install the Codex CLI, then re-run "
            "scripts/smoke_codex.sh"
        )
        return 2

    from plimsoll import safety
    from plimsoll.codex_backend import CodexExecutor
    from plimsoll.loop import PinnedContext, StepPayload

    with tempfile.TemporaryDirectory(prefix="smoke-codex-") as tmp:
        root = Path(tmp)
        env = safety.delegate_env()
        _git(root, env, "init", "--quiet")
        (root / "README.md").write_text("Scratch repo for the codex smoke.\n")
        _git(root, env, "add", "README.md")
        _git(root, env, "commit", "--quiet", "-m", "seed")

        payload = StepPayload(
            step="EXECUTE",
            pinned=PinnedContext(
                goal=(
                    "Codex smoke: prove one codex exec step can edit a file in "
                    "this worktree."
                ),
                item_id="smoke-codex",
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
        executor = CodexExecutor(codex_bin=codex_bin, timeout=600.0)
        result = executor.run_step("smoke-codex", root, payload)

        if result.text.startswith("codex step failed"):
            lowered = result.text.lower()
            if any(marker in lowered for marker in _AUTH_MARKERS):
                print(
                    "smoke_codex: codex present but not authenticated - "
                    f"nothing asserted.\n{_DISCHARGE}\n"
                    f"evidence: {result.text[:500]}"
                )
                return 2
            print(f"smoke_codex: FAIL - {result.text[:1000]}")
            return 1

        target = root / "smoke.txt"
        if not target.is_file():
            print(
                "smoke_codex: FAIL - smoke.txt was not created "
                f"(codex said: {result.text[:300]!r})"
            )
            return 1
        if target.read_text().strip() != SENTINEL:
            print(
                "smoke_codex: FAIL - smoke.txt content mismatch: "
                f"{target.read_text()[:300]!r}"
            )
            return 1

        # The accounting half. A warning rather than a failure, per the module
        # docstring: the route works and its bookkeeping does not, which an
        # operator must be able to tell apart from an outage.
        warnings: list[str] = []
        if not result.usages:
            warnings.append("no usage was parsed - `turn.completed` was not seen")
        else:
            usage = result.usages[0]
            if usage.prompt_tokens <= 0 and usage.completion_tokens <= 0:
                warnings.append(
                    "usage parsed as all-zero - the `turn.completed` payload's"
                    " token field names may have changed"
                )
        if not executor.sessions.get("smoke-codex"):
            warnings.append(
                "no session id was captured - `thread.started` was not seen, so"
                " per-item session resume would start fresh every step"
            )

        usage = result.usages[0] if result.usages else None
        tokens = (
            f"prompt={usage.prompt_tokens} completion={usage.completion_tokens}"
            if usage
            else "unparsed"
        )
        print(
            f"smoke_codex: PASS - sentinel landed; usage {tokens}"
            f" cost_usd=unmetered (subscription)"
        )
        for warning in warnings:
            print(f"smoke_codex: WARNING - {warning}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
