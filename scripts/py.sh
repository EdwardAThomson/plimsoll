#!/usr/bin/env bash
# core-plan-1b item 1b-7: canonical interpreter resolver for `verify` strings.
# Runs the resolved python with the args given, so verify commands execute
# from a bare shell at any checkout root.
# Exit codes: 2 when no interpreter exists; otherwise python's own exit.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd -P)"
# Derived from this script, not hardcoded: the absolute path silently
# stopped resolving when the project was renamed, and the fallback to system
# python3 turned that into a missing-dependency error three layers down.
REPO_VENV_PY="$SCRIPT_DIR/../.venv/bin/python"

if [[ -x "$REPO_ROOT/.venv/bin/python" ]]; then
    PY="$REPO_ROOT/.venv/bin/python"
elif [[ -x "$REPO_VENV_PY" ]]; then
    PY="$REPO_VENV_PY"
elif command -v python3 >/dev/null 2>&1; then
    PY="$(command -v python3)"
else
    echo "py.sh: no python interpreter found" >&2
    exit 2
fi

exec "$PY" "$@"
