#!/usr/bin/env bash
# One real OpenRouter call: a tool call, token counts, and a reported charge.
# This route is metered, so it costs money and is the operator's to run. Exit
# codes: 0 pass, 2 no OPENROUTER_API_KEY (preconditions unmet, nothing
# asserted), 1 fail.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_VENV_PY="$SCRIPT_DIR/../.venv/bin/python"
if [[ -x "$REPO_VENV_PY" ]]; then
    PY="$REPO_VENV_PY"
else
    PY="$(command -v python3)"
fi

cd "$SCRIPT_DIR/.."
exec "$PY" -m plimsoll.smoke_openrouter "$@"
