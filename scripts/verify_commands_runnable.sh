#!/usr/bin/env bash
# core-plan-1b item 1b-7 verify: every `verify` string in core-plan.md and
# core-plan-1b.md executes from a bare shell.
#
# "Executes from a bare shell" is asserted at the level the 1b-6 toolchain
# preflight defines: every required binary in the command resolves under a
# bare system PATH (or root-relative + executable), and the string parses as
# shell. Literally running every verify is impossible — unticked items name
# test files that do not exist yet. A missing root-relative path on an
# UNTICKED item is that item's future deliverable and is tolerated; on a
# ticked item it fails.
#
# Exit codes: 0 all runnable, 1 fail (offenders listed), 2 no interpreter.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$SCRIPT_DIR/.."

exec scripts/py.sh - <<'EOF'
import re
import subprocess
import sys
from pathlib import Path

from build_harness import toolchain

BARE_PATH = "/usr/local/bin:/usr/bin:/bin"
ROOT = Path.cwd()
ITEM_RE = re.compile(r"^- \[( |x)\]")
SPAN_RE = re.compile(r"`([^`]+)`")

failures: list[str] = []
pending: list[str] = []
checked = 0

for plan in ("core-plan.md", "core-plan-1b.md"):
    ticked = False
    for lineno, line in enumerate((ROOT / plan).read_text().splitlines(), 1):
        m = ITEM_RE.match(line)
        if m:
            ticked = m.group(1) == "x"
            continue
        if "*verify:*" not in line:
            continue
        span = SPAN_RE.search(line)
        if not span:
            failures.append(f"{plan}:{lineno}: no backtick command span")
            continue
        cmd = span.group(1)
        checked += 1
        where = f"{plan}:{lineno}: `{cmd}`"
        if subprocess.run(["sh", "-n", "-c", cmd], capture_output=True).returncode:
            failures.append(f"{where} — does not parse as shell")
            continue
        missing = toolchain.missing_binaries([cmd], ROOT, env={"PATH": BARE_PATH})
        hard = [b for b in missing if "/" not in b or ticked]
        soft = [b for b in missing if "/" in b and not ticked]
        if hard:
            failures.append(f"{where} — missing: {', '.join(hard)}")
        if soft:
            pending.append(f"{where} — pending deliverable: {', '.join(soft)}")

for note in pending:
    print(f"note: {note}")
if failures:
    print(f"{len(failures)} of {checked} verify strings not runnable from a bare shell:")
    for failure in failures:
        print(f"  {failure}")
    sys.exit(1)
print(f"all {checked} verify strings runnable from a bare shell (PATH={BARE_PATH})")
EOF
