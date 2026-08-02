# Blocked

Items that could not run to exit 0 on this machine, what is owed, and the
exact command that discharges each. Per `core-plan.md`, a `verify` that exits
2 means preconditions were unmet and **nothing was asserted** — the item is
built but not ticked.

## Item 6 — Live backend smoke

- **Status:** built; `scripts/smoke_live.sh` executed 2026-07-29 and exited
  **2** (preconditions unmet). Not ticked.
- **Owed:** an Anthropic API key on this machine. The environment was probed
  fresh this run: neither `ANTHROPIC_API_KEY` nor the legacy `CLAUDE_API_KEY`
  is set (llm-backends' key canon, `llm_backends._env.anthropic_api_key`).
- **Discharging command:**

  ```sh
  ANTHROPIC_API_KEY=<key> scripts/smoke_live.sh
  ```

  Exit 0 = one real call through llm-backends returned ≥1 tool call and
  nonzero usage token counts; the item may then be ticked.

Nothing else is owed at this point.
