---
harness:
  generated_by: build-harness/0.1
  run_id: r_f0d47e59d627
  generated_at: 2026-07-30T12:10:16Z
  regenerable: true
---

# Assumptions

### Persistence mechanism is unspecified — 'persist across restarts' could mean a JSON file, a SQLite database, or a pickle.

- choice: A single JSON file written atomically (tempfile + os.replace), path configurable via --data / TODO_DB, defaulting to ./todo_data.json.
- rejected: stdlib sqlite3 — also dependency-free and more robust under concurrency, but overkill for a single-user list and makes the data file less inspectable during verification.
- reversal_cost: moderate

### 'Serve it over HTTP' does not name a server or port.

- choice: http.server.ThreadingHTTPServer with a custom BaseHTTPRequestHandler, bound to 127.0.0.1, default port 8000, overridable with --port.
- rejected: A raw socket/asyncio HTTP implementation — more code and more ways to be subtly wrong for zero benefit, since http.server is stdlib.
- reversal_cost: cheap

### UI architecture: server-rendered HTML forms vs. a JSON API with client-side JavaScript.

- choice: Server-rendered HTML with plain form POSTs and POST/Redirect/GET (303), no JavaScript required.
- rejected: A fetch()-driven single-page UI over a JSON API — nicer interaction, but untestable without a JS engine in this environment and adds no capability the prompt asked for.
- reversal_cost: expensive

### 'Filter by status' does not enumerate the statuses or say how the filter is expressed.

- choice: Three filters — all / active / done — expressed as a `?filter=` query parameter with links in the UI; `all` is the default and an unrecognised value falls back to `all`.
- rejected: Only a done/not-done toggle, or client-side filtering — a two-state toggle gives no way back to the full list, and client-side filtering violates the no-JS decision.
- reversal_cost: cheap

### 'Mark them done' — is the done state reversible?

- choice: Toggle: a done task can be marked active again.
- rejected: One-way completion — simpler, but makes an accidental click unrecoverable and is the less common reading of a to-do app.
- reversal_cost: cheap

### Test framework and layout are unspecified beyond 'include tests'.

- choice: stdlib `unittest` under tests/, discoverable with `python -m unittest discover -s tests -t .`, mixing storage unit tests with HTTP integration tests that bind an ephemeral port against a temp data file.
- rejected: pytest — nicer ergonomics but requires a pip install, which the prompt forbids.
- reversal_cost: cheap

### Whether acceptance checks should be inline shell one-liners or committed scripts.

- choice: Committed stdlib-only scripts under scripts/ invoked by the acceptance commands, so each check is readable, re-runnable by hand, and not a fragile quoted one-liner.
- rejected: Long inline `python -c` heredocs in every acceptance command — brittle to shell quoting and impossible to debug when they fail.
- reversal_cost: cheap

### Empty or whitespace-only task text on add/edit.

- choice: Rejected: the request redirects back to the list without creating/altering a task (no 500, no blank task).
- rejected: Accepting blank tasks — trivially simpler but produces unusable rows the user cannot identify.
- reversal_cost: cheap

### Bind address — localhost only or all interfaces.

- choice: 127.0.0.1 by default, since the app has no authentication and is single-user.
- rejected: 0.0.0.0 — convenient for LAN access but exposes an unauthenticated writable app to the network.
- reversal_cost: cheap

### The environment probe shows no `python` on PATH, only the harness venv interpreter.

- choice: All verify commands name /home/edward/Projects/build-harness/.venv/bin/python explicitly, and the code targets stdlib-only Python 3.11+ so it runs under any modern interpreter; the README documents `python3`.
- rejected: Assuming `python` resolves — would make every acceptance command unrunnable in this environment.
- reversal_cost: cheap

### Whether to verify the app renders correctly in an actual browser.

- choice: Verify over real HTTP with urllib only, and record browser rendering as an acknowledged gap.
- rejected: Adding a headless-browser check — no browser-automation tooling (playwright/selenium/chromium driver) is available and installing one would require pip, which is forbidden.
- reversal_cost: moderate
