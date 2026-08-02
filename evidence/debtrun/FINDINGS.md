---
harness:
  generated_by: plimsoll/0.1
  run_id: r_6323a6e98c87
  generated_at: 2026-08-01T22:21:13Z
  regenerable: true
---

# Findings

## Established

### Verify v_ccffd8998695 counts the LEDGER-ROWS.md axis rows as 1 when there are 20, so its len(names)==len(rows) equality can never hold for a roster that satisfies the item statement.

- evidence: LEDGER-ROWS.md is not a pipe table, so the verify's first row filter yields 0 lines and it falls back to lines starting '## ', of which the file has exactly one ('## Rows' at line 16); the 20 axis rows are lines 18-37, each starting '- 2026'. Running v_ccffd8998695 verbatim against the completed 20-line roster at parts/i_d1b81cd6c5ae/axis-roster.md prints 'checks: axes 20 ledger_rows 1 unresolved_names [] bad_citations []' and exits 1. Every other clause of the verify passes: no unresolved axis name and no bad citation.
- obtained_by: Item i_d1b81cd6c5ae: read LEDGER-ROWS.md, re-executed the verify's own row-counting expression in isolation (pipe rows: 0 / final rows: 1 / dash axis rows: 20), then ran v_ccffd8998695 verbatim.

## Ruled out

Nothing ruled out yet.

## Superseded

Nothing superseded.
