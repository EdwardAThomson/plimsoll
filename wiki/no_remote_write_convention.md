---
name: no_remote_write_convention
desc: Shipped code must not contain the git remote-write verb, even in comments — tests/test_safety.py scans for the raw substring.
tags: [conventions, safety, testing]
sources: []
created: 2026-07-29T13:50:00Z
updated: 2026-07-29T13:50:00Z
---

# no_remote_write_convention

SPEC.md §8 says the harness has no remote-write path: not gated, not
allowlisted — *absent*. `tests/test_safety.py::TestNoRemoteWritePath`
enforces the strictest readable form of that: it scans every tracked `.py`
and `.sh` file under `build_harness/` and `scripts/` for the raw substring
`"pu" + "sh"` (assembled that way in the test so the test file itself
passes) and fails if it appears **anywhere — code, comments, docstrings,
prose included**.

The trap: the banned substring is an ordinary English word (the verb you'd
use for shoving an fd through an exec, spelled `pu` + `sh`). A docstring
using it innocently fails the suite even though it has nothing to do with
git remotes. This has bitten a module docstring once already; the fix is to
reword (e.g. "carry", "force", "send").

Practical rules for anyone touching shipped code in this repo:

- Before committing a new or edited file under `build_harness/` or
  `scripts/`, avoid the verb entirely — in identifiers, strings, comments,
  and prose. Synonyms are always available.
- Files outside those two directories (tests, docs, wiki, plans, memory) are
  not scanned; write normally there. `tests/test_safety.py` itself
  demonstrates the assembled-substring idiom if a test must name it.
- Do not "fix" a failure by loosening the scan: the strict form is the point
  (a substring scan cannot be fooled by a commented-out or string-built
  invocation), and SPEC.md §8 owns the decision.
- The rename extends to identifiers taken from the contract documents: the
  SPEC names its fifth autonomy flag with the banned verb, so the shipped
  dataclass field is `auto_remote_write` (`build_harness/presets.py`).
  When SPEC vocabulary collides with the scan, rename in shipped code and
  keep the SPEC spelling only in unscanned files (tests may quote it).
