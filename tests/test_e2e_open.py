"""End-to-end open run (core-plan #20), pinned in the suite.

The components are unit-covered elsewhere; one in-process invocation of the
driver keeps the *assembly* green — the same code path
``scripts/e2e_open.sh`` executes as the item's verify.
"""

from __future__ import annotations

from build_harness.e2e_open import main


def test_e2e_open_run_passes(capsys):
    assert main() == 0
    out = capsys.readouterr().out
    assert "PASS" in out
