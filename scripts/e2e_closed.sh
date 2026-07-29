#!/usr/bin/env bash
# core-plan item 19 verify: end-to-end closed run on the faux backend.
# Exit codes: 0 pass, 2 preconditions unmet (no git), 1 fail.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_VENV_PY="/home/edward/Projects/build-harness/.venv/bin/python"
if [[ -x "$REPO_VENV_PY" ]]; then
    PY="$REPO_VENV_PY"
else
    PY="$(command -v python3)"
fi

cd "$SCRIPT_DIR/.."
exec "$PY" -m build_harness.e2e_closed "$@"
