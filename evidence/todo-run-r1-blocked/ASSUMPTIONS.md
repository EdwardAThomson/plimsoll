---
harness:
  generated_by: build-harness/0.1
  run_id: r_2bafbad92ca9
  generated_at: 2026-07-30T01:33:03Z
  regenerable: true
---

# Assumptions

### 'Web app' does not say whether the UI should be server-rendered forms or a JavaScript client against a JSON API.

- choice: Serve one static HTML page from the Python server and drive all operations through a JSON API with vanilla fetch() JavaScript, so the API is directly testable over HTTP.
- rejected: Pure server-rendered HTML forms with POST + redirect and no JavaScript, which would work without JS but makes filtering/editing assertions coarser and couples tests to HTML scraping.
- reversal_cost: moderate

### 'Tasks persist across restarts' does not name a storage mechanism; the stdlib offers both a JSON file and sqlite3.

- choice: A single JSON file written atomically (temp file + os.replace), path overridable via the TODO_DB env var, defaulting to todo_data.json in the working directory.
- rejected: sqlite3 via the stdlib module — more robust for concurrency but heavier and unnecessary for a single-user list; also harder to eyeball in review.
- reversal_cost: moderate

### No port or bind address was specified.

- choice: Bind 127.0.0.1 on port 8000 by default, overridable with the PORT env var (tests use explicit non-default ports and temp store files to avoid collisions).
- rejected: Binding 0.0.0.0 on port 80 or a random port — 0.0.0.0 exposes an unauthenticated app to the network, and a random port makes the documented URL unstable.
- reversal_cost: cheap

### 'Filter by status' does not enumerate the statuses or say how the filter is requested.

- choice: Exactly three filters — all, active, done — selected by the `?status=` query parameter on GET /api/tasks and by buttons in the UI; an unrecognised value is treated as `all`.
- rejected: A richer status enum (e.g. todo/in-progress/done/archived) or client-side-only filtering with no server support, which would be untestable at the API level.
- reversal_cost: cheap

### 'Mark them done' does not say whether un-marking is required.

- choice: Done is a toggleable boolean — the same PUT endpoint and the same checkbox can set it true or false.
- rejected: A one-way, irreversible done transition, which would be a surprising and hostile behaviour for a to-do list.
- reversal_cost: cheap

### Task identity is unspecified (position, incrementing integer, or opaque id).

- choice: Each task gets an opaque string id from uuid.uuid4() plus a created-at ISO timestamp; the list is returned in creation order.
- rejected: Array-index or auto-increment integer identity, which breaks or silently retargets after deletes and reorders.
- reversal_cost: moderate

### 'Include tests' does not specify a framework, and the environment's Python is a venv interpreter with no third-party test runner guaranteed.

- choice: stdlib `unittest`, discovered with `python -m unittest discover -s tests -t .`, covering both the store layer directly and the HTTP layer against a live server on an ephemeral port.
- rejected: pytest, which would violate the no-pip-installs constraint and may not be present in the probed interpreter.
- reversal_cost: cheap

### 'Serve it over HTTP' does not pick a server implementation, and http.server's default handler is single-threaded.

- choice: Use http.server.ThreadingHTTPServer with a BaseHTTPRequestHandler subclass, guarding store mutations with a threading.Lock so concurrent browser requests cannot corrupt the file.
- rejected: Plain single-threaded HTTPServer (simpler, but one hung request blocks the browser) and a hand-rolled socket server (needless complexity).
- reversal_cost: cheap

### Project layout and naming were not specified.

- choice: Package `todoapp/` (store.py, server.py, static assets) with a thin `app.py` launcher at the repo root and tests under `tests/`, so acceptance commands have stable paths.
- rejected: A single flat script containing server, storage, HTML, CSS and JS, which is shorter but makes the store layer awkward to unit-test in isolation.
- reversal_cost: moderate

### Whether the run should be committed to git, given the target is already a clean git repository on branch master.

- choice: Commit the work to the existing repository on the current branch and finish with a clean working tree.
- rejected: Leaving files uncommitted, or initialising a new repo / branching — the repo already exists and is clean, so committing in place is the least surprising outcome.
- reversal_cost: cheap

### Front-end asset delivery: inline everything in one HTML string versus separate static files.

- choice: Separate static files (index.html, app.js, styles.css) served from todoapp/static/ by the same handler, with a strict path check so no file outside that directory can be read.
- rejected: Inlining CSS/JS into a Python string literal — fewer files, but unreadable and it makes the 'no external assets' and 'UI wires up all actions' checks harder to express.
- reversal_cost: cheap
