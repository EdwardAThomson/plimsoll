#!/usr/bin/env bash
# core-plan item 20 verify: end-to-end open run on the faux backend.
# Exit codes: 0 pass, 2 preconditions unmet (no git, or the deliberately
# nonexistent probe target exists), 1 fail.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
# Derived from this script, not hardcoded: the absolute path silently
# stopped resolving when the project was renamed, and the fallback to system
# python3 turned that into a missing-dependency error three layers down.
REPO_VENV_PY="$SCRIPT_DIR/../.venv/bin/python"
if [[ -x "$REPO_VENV_PY" ]]; then
    PY="$REPO_VENV_PY"
else
    PY="$(command -v python3)"
fi

cd "$SCRIPT_DIR/.."
exec "$PY" -m plimsoll.e2e_open "$@"
