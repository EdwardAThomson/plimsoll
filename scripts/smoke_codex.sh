#!/usr/bin/env bash
# One real `codex exec` step in a scratch git worktree, usage parsed from the
# --json event stream. This is the only thing that can discharge what the
# Codex route's tests deliberately cannot: they use recorded fixtures and
# never run the binary. Exit codes: 0 pass, 2 codex absent or not logged in
# (preconditions unmet, nothing asserted), 1 fail.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
# Derived from this script, not hardcoded, for the reason smoke_delegate.sh
# gives: the absolute path silently stopped resolving when the project was
# renamed.
REPO_VENV_PY="$SCRIPT_DIR/../.venv/bin/python"
if [[ -x "$REPO_VENV_PY" ]]; then
    PY="$REPO_VENV_PY"
else
    PY="$(command -v python3)"
fi

cd "$SCRIPT_DIR/.."
exec "$PY" -m plimsoll.smoke_codex "$@"
