"""End-to-end closed run (core-plan #19), pinned in the suite.

The components are unit-covered elsewhere; one in-process invocation of the
driver keeps the *assembly* green — the same code path
``scripts/e2e_closed.sh`` executes as the item's verify.
"""

from __future__ import annotations

from build_harness.e2e_closed import main


def test_e2e_closed_run_passes(capsys):
    assert main() == 0
    out = capsys.readouterr().out
    assert "PASS" in out
