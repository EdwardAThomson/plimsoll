---
harness:
  generated_by: build-harness/0.1
  run_id: r_abe87faeb35f
  generated_at: 2026-07-30T11:39:16Z
  regenerable: true
---

# Assumptions

### "Serve it over HTTP" does not say which server technology to use within the stdlib.

- choice: Use http.server.ThreadingHTTPServer with a custom BaseHTTPRequestHandler subclass.
- rejected: Rejected socketserver with hand-rolled HTTP parsing, and rejected wsgiref.simple_server (WSGI adds an abstraction layer with no benefit for a single-file-scale app).
- reversal_cost: moderate

### The prompt does not specify the UI architecture — server-rendered HTML versus a JS frontend calling a JSON API.

- choice: Server-rendered HTML with plain <form> POSTs and post/redirect/get; no JavaScript required.
- rejected: Rejected a fetch/JSON single-page app, which would need client-side state and would make the no-JS path unusable.
- reversal_cost: expensive

### "Tasks persist across restarts" does not name a storage format.

- choice: A single JSON file (default data/tasks.json), rewritten atomically via temp file + os.replace.
- rejected: Rejected sqlite3 (also stdlib) as more machinery than a single-user list needs, and rejected pickle for being opaque and unsafe to hand-edit.
- reversal_cost: moderate

### "Filter by status" does not define the filter set or how the filter is carried.

- choice: Three filters — all (default), active, done — carried in the query string as ?filter=..., preserved across mutations by echoing it in redirect URLs.
- rejected: Rejected storing the current filter in a cookie or server-side session, which hides state from the URL and breaks bookmarking/back-button behaviour.
- reversal_cost: cheap

### "Mark them done" is one-directional as written; unmarking is not mentioned.

- choice: Implement done as a reversible toggle, so a task can be un-completed.
- rejected: Rejected a one-way irreversible completion, which makes an accidental click unrecoverable and makes the 'active' filter lossy.
- reversal_cost: cheap

### "Include tests" does not name a framework, and pytest cannot be installed.

- choice: unittest from the standard library, discovered with `python -m unittest discover -s tests -t .`; HTTP handler tests drive a real server on an ephemeral port via urllib.request.
- rejected: Rejected pytest (needs pip, forbidden) and rejected mocking the handler in isolation instead of exercising a live socket, which would not prove the server actually serves.
- reversal_cost: cheap

### No host or port was specified.

- choice: Default to 127.0.0.1:8000, overridable with --host/--port; tests and smoke checks bind port 0 (ephemeral) to avoid collisions.
- rejected: Rejected binding 0.0.0.0 by default, which would expose an unauthenticated app to the local network.
- reversal_cost: cheap

### The prompt does not state where the data file lives or whether it belongs in version control.

- choice: data/tasks.json relative to the working directory, overridable with --data-file, and git-ignored.
- rejected: Rejected committing a seeded tasks.json, which would make every run dirty the working tree and conflate fixture data with user data.
- reversal_cost: cheap

### Behaviour on invalid input (empty task text, unknown task id, unknown URL path) is unspecified.

- choice: Empty/whitespace-only text is rejected and the list is re-rendered with an error message; unknown task id returns 404; unknown path returns 404; no unhandled exception may reach the socket.
- rejected: Rejected silently ignoring bad input, which gives the user no feedback and hides bugs from the tests.
- reversal_cost: cheap

### Whether the app needs styling at all, and if so how CSS is delivered without network access.

- choice: Minimal inline CSS embedded in the served HTML — readable and self-contained.
- rejected: Rejected a CDN stylesheet (fails offline) and rejected unstyled bare HTML (the prompt asks for a browser-usable app).
- reversal_cost: cheap

### Docker and make are present in the environment and could be used to wrap running/testing.

- choice: Do not use them; every documented and verified command is a direct call to the probed interpreter at /home/edward/Projects/build-harness/.venv/bin/python.
- rejected: Rejected a Makefile/Dockerfile wrapper, which adds an indirection layer the prompt never asked for.
- reversal_cost: cheap

### Whether browser rendering must be verified programmatically, given no browser-automation tooling exists and pip is forbidden.

- choice: Verify at the HTTP layer — assert status codes, headers, and the presence/absence of expected markup in the served HTML — and record visual rendering as an acknowledged unverifiable gap.
- rejected: Rejected installing Playwright or Selenium (violates the stdlib-only/no-pip constraint) and rejected claiming browser rendering as verified without evidence.
- reversal_cost: moderate

### The target directory has no documentation and the prompt does not request any.

- choice: Write README.md covering run instructions, CLI flags, data-file location, test commands, and the design rationale (per the harness documentation decision: create).
- rejected: Rejected shipping code with no README, leaving the operator to read source to find the entry point.
- reversal_cost: cheap

### acceptance criterion lacks a runnable command: The app renders and behaves correctly in a real graphical browser as judged by a human (visual layout, styling, click-through feel).

- choice: record as an acknowledged gap, not an ## Acceptance entry
- rejected: writing an acceptance entry that cannot fail
- reversal_cost: cheap
