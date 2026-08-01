## 2026-07-30 — i_cc7da134bd57 — Create the repo skeleton: `todo/` package (with `__init__.py`), `tests/`, `scripts/`, a `.gitignore`, and `scripts/stdlib_check.py` which walks a root path (default '.', skipping .git/.venv/__pycache__), ast-parses every *.py, flags any absolute import whose root module is neither in sys.stdlib_module_names nor a local module/package under that root, prints 'stdlib_check: <N> files scanned, <M> violations' and exits non-zero when M>0 — and add no dependency-declaring files anywhere in the tree.

**COMMIT NOTE for i_cc7da134bd57 — committed, tree clean**

Commit `79d565c` on `master`: `r_f0d47e59d627: repo skeleton and stdlib-only import gate`. Followed the run's existing message convention (`r_f0d47e59d627: ` prefix, matching `1221b9e`), with a body recording the stdlib_check semantics — pruned dirs, relative imports exempt, unparseable file counts as a violation, summary line printed on both paths.

Contents: exactly the 4 staged files, +100/-0 — `.gitignore`, `scripts/stdlib_check.py`, `tests/__init__.py`, `todo/__init__.py`. Nothing else swept in; `__pycache__` dirs left by the earlier compileall are gitignored and stayed out. `git status` is empty afterwards.

Post-commit re-verify from the committed tree, all three item commands still green: `NO DEP FILES`, `SKELETON OK`, `stdlib_check: 3 files scanned, 0 violations` exit 0. Committed tree is the 3 harness docs plus the 4 new files — no dependency-declaring file anywhere.

Item i_cc7da134bd57 is done and can move to satisfied. Next up by deps is **i_842b189fb73f** — `todo/store.py` with `class TaskStore` (`add`, `tasks(status=...)`, `set_done`, `edit`, `delete`), JSON-persisting on every mutation, loading in `__init__`, treating missing/empty/corrupt files as an empty list. Its verify command exercises insertion order, unique ids, `active + done == all`, reload-equals-live-state, and the missing-file case, and its negative control asserts those invariants are violated — so plain `sys.path.insert(0, '.')` + `from todo.store import TaskStore` must work from the repo root, which the committed package layout supports.

Still carried forward for i_6b0c5d028065 (not yet resolved, does not affect the store): SPEC says the data file defaults to `./todo_data.json`, the frozen checklist says `--data` → `TODO_DB` → `TODO_DATA` → `./todo.json`; SPEC/ASSUMPTIONS say `?filter=`, the checklist says `?status=`. Follow the checklist and accept both param names.

## 2026-07-30 — i_842b189fb73f — Implement the persistence layer in `todo/store.py` as `class TaskStore` with `__init__(self, path)`, `add(text) -> task dict with keys id/text/done`, `tasks(status='all'|'active'|'done') -> list of task dicts in insertion order`, `set_done(task_id, done)`, `edit(task_id, text)`, `delete(task_id) -> bool`, persisting the task list as JSON to `path` on every mutation, loading it in `__init__`, and treating a missing/empty/corrupt file as an empty list — stdlib only.

Committed and re-verified clean.

---

**COMMIT NOTE for i_842b189fb73f — committed, tree clean**

Commit `6cb5ce3` on `master`: `r_f0d47e59d627: JSON persistence layer (TaskStore)`. Followed the run's message convention (`r_f0d47e59d627: ` subject, prose body, `Co-Authored-By` trailer, matching `79d565c`). The body records the design decisions a later reader would otherwise have to reverse-engineer: atomic temp-file-plus-`os.replace` write and why the temp file shares the destination directory, the five ways a data file loads as empty, per-record coercion vs skipping, why records are JSON-native only, the high-water-mark id rationale and its restart caveat, id coercion returning not-found instead of raising, and the in-process-only `RLock`.

Contents: exactly the one staged file, +221/-0 — `todo/store.py`. Nothing else swept in; `__pycache__` from the compileall runs is gitignored and stayed out. `git status` empty afterwards.

Post-commit re-verify from the committed tree: item verify green at `store checks: 16`, exit 0 (matches `assertion_regex: store checks: (\d+)`). Also still green: `stdlib_check: 4 files scanned, 0 violations`, `compileall -q todo tests scripts`, `NO DEP FILES`. Tracked tree is the 5 harness/doc files plus 4 source files — no dependency-declaring file anywhere.

Item i_842b189fb73f is done and can move to satisfied. Next up by deps is **i_6b0c5d028065** — `todo/server.py` plus `todo/__main__.py` so `python -m todo --port N` serves the UI.

**Store API the server can rely on** (as committed): `TaskStore(path)`; `add(text) -> dict` (raises `ValueError` on blank text); `tasks(status='all') -> list[dict]` in insertion order, unknown status falls back to `all`; `set_done(task_id, done) -> bool`, `edit(task_id, text) -> bool` (also raises `ValueError` on blank text), `delete(task_id) -> bool` — `False` means no such task; `get(task_id) -> dict | None`. Record is `{"id": int, "text": str, "done": bool, "created_at": ISO-8601 UTC str}`. Ids are coerced with `int()` internally, so form-field strings resolve and junk (`"abc"`, `""`, `None`, `"1.5"`) returns falsy without raising — i_a278ddc33dc0's "non-numeric id must not 5xx" is already covered at the store layer. Readers return copies. `STATUSES = ("all", "active", "done")` is exported for building the filter links.

**Two things the server must do itself:** pre-check blank/whitespace-only text before calling `add`/`edit` and redirect (ASSUMPTIONS line 55), rather than relying on the `ValueError`; and use `ThreadingHTTPServer`, which the store's `RLock` was written for.

**Now due for a decision in i_6b0c5d028065** (carried since the skeleton): SPEC line 63 says the data file defaults to `./todo_data.json` while the frozen checklist says `--data` → `TODO_DB` → `TODO_DATA` → `./todo.json`; SPEC/ASSUMPTIONS say `?filter=` while the checklist says `?status=`. The checklist is frozen and its verify commands set `TODO_DB`/`TODO_DATA`, so follow the checklist and accept both query-param names. `.gitignore` already ignores `todo.json` and `todo_data.json`, so either default stays untracked.

**Note for i_fb7984fd4931:** the execute step's ad-hoc probes (corrupt/empty/binary/non-list files, partial recovery from a damaged list, blank-text rejection, id non-reuse, junk ids, unicode and 4KB text round-trip, file-matches-memory after each mutation, nested-dir creation with no stray `.todo-*` temp files, 160 concurrent adds with unique ids, insertion order across edit/toggle/delete/reload, copy semantics) were not committed — they map closely onto `tests/test_store.py` cases and are worth porting there.

## 2026-07-30 — i_6b0c5d028065 — Implement the HTTP server and HTML UI in `todo/server.py` plus `todo/__main__.py` so `python -m todo --port N` starts it: read the data file from `--data PATH`, else env `TODO_DB`, else env `TODO_DATA`, else `./todo.json`; GET `/` returns 200 with an HTML content type and a page containing an add `<form>`, the task list, and all/active/done filter links honouring `?status=`; POST `/add`, `/toggle`, `/edit`, `/delete` (task id in form fields) mutate the store and reply 303 back to the list preserving the current status filter; every rendered task text is escaped with `html.escape`; unknown paths return 404 and missing/empty form fields return 4xx or redirect instead of raising.

Committed and re-verified clean.

---

**COMMIT NOTE for i_6b0c5d028065 — committed, tree clean**

Commit `7883f0a` on `master`: `r_f0d47e59d627: HTTP server and HTML UI`. Followed the run's message convention (`r_f0d47e59d627: ` subject, prose body, `Co-Authored-By` trailer, matching `6cb5ce3`). The body records what a later reader could not recover from the code: which SPEC/checklist conflicts were resolved and why, that bad input is answered rather than raised (400 from `_dispatch`, `_HttpError` for intended 404/413, blank text redirecting without mutating, junk ids delegated to the store), the 1 MiB body cap and tolerant `parse_qs`, why `html.escape`'s default `quote=True` is what protects the edit field's `value=`, why rows carry `data-id`/`data-done` markers, and why HTTP/1.0 plus explicit `Content-Length`, `daemon_threads`, `make_server`, and the bound-port print were chosen.

Contents: exactly the 2 staged files, +475/-0 — `todo/server.py` (+467), `todo/__main__.py` (+8). Nothing else swept in; `__pycache__` is gitignored and stayed out. `git status` empty afterwards.

Post-commit re-verify from the committed tree, all green: item verify `OK: GET / serves HTML UI` exit 0; `stdlib_check: 6 files scanned, 0 violations`; `compileall -q todo tests scripts`; `NO DEP FILES`. Tracked tree is the 5 harness/doc files plus 6 source files. The execute step's negative control on port 8732 failed as designed (`AssertionError: inverted: page should have no form`, exit 1).

Item i_6b0c5d028065 is done and can move to satisfied. Next up by deps is **i_44551e632817** — `scripts/_checklib.py` plus `scripts/e2e_check.py`.

**HTTP surface the check scripts and tests can rely on** (as committed):

- Entry point `python -m todo [--port N] [--host H] [--data PATH] [--verbose]`. Port default 8000, host default 127.0.0.1, `--port 0` binds a free port. Startup line on **stdout**, flushed: `todo: serving http://127.0.0.1:<PORT>/ (data: <abspath>)` — parse it for the port when spawning with `--port 0`. `p.terminate()` exits within 10 s (probed).
- Data file precedence `--data` → `TODO_DB` → `TODO_DATA` → `./todo.json`; empty env values are skipped. `TODO_VERBOSE=1` or `--verbose` re-enables the access log, which is otherwise silent.
- `GET /` and `/index.html` → 200 `text/html; charset=utf-8`. `?status=all|active|done`, `?filter=` accepted as an alias, unknown value → `all`. `HEAD /` → 200, headers only.
- `POST /add` (field `text`), `/toggle` (`id`, optional `done`), `/edit` (`id`, `text`), `/delete` (`id`) → **303** with `Location: /` for `all` and `/?status=<s>` otherwise; each accepts a `status` field that is echoed into the redirect. `/toggle` with no `done` field flips the current state; `done` accepts `1/true/yes/on/done` as true, anything else false.
- Unknown path → 404 for GET and POST. Body over 1 MiB → 413. Blank/whitespace text on add/edit → 303, no mutation. Unknown, non-numeric, empty or missing id → 303, no mutation.
- Stable markers for parsing: rows are `<li class="task" data-id="N" data-done="true|false">` with the visible text in `<span class="text">…</span>`; filter links are `href="/"`, `href="/?status=active"`, `href="/?status=done"`, the active one carrying `class="current"`. Working regexes: `r'<li class="task" data-id="(\d+)" data-done="(true|false)">'` and `r'<span class="text">(.*?)</span>'`.
- In-process alternative to spawning: `make_server(data_path, port=0)` returns an unstarted `ThreadingHTTPServer` — read `server.server_address[1]`, run `serve_forever` on a daemon thread, then `shutdown()` + `server_close()`. `build_handler(store, verbose)` binds a handler class to an existing `TaskStore`.
- Note for `_checklib`: `urllib.request` follows the 303 as a GET, so a POST helper that wants the raw 303 and `Location` must use `http.client` (or a no-redirect opener) — the e2e/robustness checks need the raw status to distinguish 3xx from 4xx.

**Note for i_fb7984fd4931 and the check-script items:** the execute step's uncommitted probes were 61 HTTP smoke checks (full CRUD over real HTTP with 303s preserving the filter, insertion order, filter views splitting and summing, markup payload absent raw / present escaped / round-tripping in both the row text and the edit `value=`, 404s for unknown GET and POST paths, bogus `?status=`, `?filter=` alias, missing/empty/whitespace fields, unknown and non-numeric ids on all three id routes, 200 KB text, `text=%E2%2&id=%%%`, POST with no body, `HEAD /`, page still serving after the abuse, and full state including done flags surviving a process restart) plus 10 wiring checks (data-file precedence, empty-env skipping, `make_server(port=0)` serving in-process and writing the data file). They map almost one-to-one onto `tests/test_http.py` cases and the four check scripts — worth porting rather than re-deriving.

**Note for i_8390774b5dc3 (README):** document `--port` (default 8000), `--host` (default 127.0.0.1), `--data` with the `TODO_DB`/`TODO_DATA`/`./todo.json` fallback chain, `--verbose`, and the endpoint table above. SPEC line 63's `todo_data.json` is superseded by `./todo.json`; SPEC/ASSUMPTIONS `?filter=` is superseded by `?status=` (alias still honoured). Both filenames are already gitignored.

## 2026-07-30 — i_6b0c5d028065 — Implement the HTTP server and HTML UI in `todo/server.py` plus `todo/__main__.py` so `python -m todo --port N` starts it: read the data file from `--data PATH`, else env `TODO_DB`, else env `TODO_DATA`, else `./todo.json`; GET `/` returns 200 with an HTML content type and a page containing an add `<form>`, the task list, and all/active/done filter links honouring `?status=`; POST `/add`, `/toggle`, `/edit`, `/delete` (task id in form fields) mutate the store and reply 303 back to the list preserving the current status filter; every rendered task text is escaped with `html.escape`; unknown paths return 404 and missing/empty form fields return 4xx or redirect instead of raising.

COMMIT NOTE for i_6b0c5d028065 — committed, tree clean

Two commits on `master`:
- `7883f0a` `r_f0d47e59d627: HTTP server and HTML UI` — exactly the 2 staged files, +475/-0 (`todo/server.py` +467, `todo/__main__.py` +8). Nothing else swept in; `__pycache__` is gitignored and stayed out.
- `a2bd932` `r_f0d47e59d627: devlog note for i_6b0c5d028065` — the DEVLOG entry, matching the run's pattern of a separate devlog commit.

Both follow the run's message convention (`r_f0d47e59d627: ` subject, prose body, `Co-Authored-By` trailer, matching `6cb5ce3`). The code commit's body records what the code alone doesn't say: which SPEC/checklist conflicts were resolved and why, that bad input is answered rather than raised (400 from `_dispatch`, `_HttpError` for intended 404/413, blank text redirecting without mutating, junk ids delegated to the store), the 1 MiB body cap and tolerant `parse_qs`, why `html.escape`'s default `quote=True` is what protects the edit field's `value=`, why rows carry `data-id`/`data-done`, and the rationale for HTTP/1.0 with explicit `Content-Length`, `daemon_threads`, `make_server`, and printing the bound port.

Post-commit re-verify from the committed tree, all green: item verify `OK: GET / serves HTML UI` exit 0; `stdlib_check: 6 files scanned, 0 violations`; `compileall -q todo tests scripts`; `NO DEP FILES`. `git status` empty. Tracked tree is the 5 harness/doc files plus 6 source files — no dependency-declaring file anywhere.

Item i_6b0c5d028065 is done and can move to satisfied. Next up by deps is **i_44551e632817** — `scripts/_checklib.py` (counting `expect`, `TODO_CHECK_INVERT=1` inversion, server-spawn context manager, GET/POST helpers, `summary(name)`) plus `scripts/e2e_check.py`.

Committed HTTP surface the next items can rely on — recorded in full in DEVLOG under this item, in brief:
- `python -m todo [--port N] [--host H] [--data PATH] [--verbose]`; port default 8000, host 127.0.0.1, `--port 0` binds free. Startup line on flushed stdout: `todo: serving http://127.0.0.1:<PORT>/ (data: <abspath>)`. `terminate()` exits within 10 s.
- Data file `--data` → `TODO_DB` → `TODO_DATA` → `./todo.json`, empty env values skipped. Access log silent unless `--verbose`/`TODO_VERBOSE`.
- `GET /` → 200 HTML, `?status=` canonical with `?filter=` alias, unknown → `all`. POSTs `/add`, `/toggle`, `/edit`, `/delete` → 303 to `/` or `/?status=<s>`, echoing a submitted `status` field. Unknown path → 404 (GET and POST), >1 MiB → 413, blank text or bad/missing id → 303 with no mutation.
- Parse rows with `r'<li class="task" data-id="(\d+)" data-done="(true|false)">'` and `r'<span class="text">(.*?)</span>'`; filter links `href="/"`, `href="/?status=active"`, `href="/?status=done"`, active one `class="current"`.
- `make_server(path, port=0)` + daemon `serve_forever` thread is the in-process alternative for `tests/test_http.py`.
- Caveat for `_checklib`: `urllib.request` follows the 303 as a GET, so a POST helper needing the raw 303 and `Location` must use `http.client` or a no-redirect opener — the e2e and robustness checks depend on telling 3xx from 4xx.


## 2026-07-30 — i_44551e632817 — Add `scripts/_checklib.py` — an `expect(cond, msg)` that counts every check and, when env `TODO_CHECK_INVERT=1` is set, raises on conditions that are true (so any check script can be driven to fail through the identical assertion path); a context manager that spawns `python -m todo` on a free port with `TODO_DB` pointed at a fresh temp data file and waits for readiness; urllib GET/POST-form helpers returning (status, body) without following redirects blindly; and a `summary(name)` printing '<name> checks: <N>' — then add `scripts/e2e_check.py` which, over real HTTP with plain form POSTs and no JS, adds a task and asserts it appears, edits it and asserts the new text appears and the old does not, toggles it done and asserts it is in the done view, toggles it back, deletes it and asserts the task count drops by one and the text is gone, exiting non-zero on any failed check.

**COMMIT NOTE for i_44551e632817 — committed, tree clean**

`de04080` `r_f0d47e59d627: acceptance check harness and end-to-end check` — exactly the 2 staged files, +485/-0 (`scripts/_checklib.py` +353, `scripts/e2e_check.py` +132). The commit body records the reasoning the code cannot show: why inversion flips rather than skips, why the failure message avoids the `checks: <N>` shape, why the startup line is read behind a thread and a timeout, why `http.client` replaces `urllib.request`, and why the e2e script uses a bystander task and disjoint texts.

Post-commit re-verify from the committed tree, all green: `scripts/e2e_check.py` → `e2e checks: 37`, exit 0 (37 on each of 3 consecutive runs); `TODO_CHECK_INVERT=1 scripts/e2e_check.py` → `e2e: inverted check 1 held: GET / serves the list`, exit 1, and its output does not match `checks: (\d+)`; `stdlib_check: 8 files scanned, 0 violations`; `compileall -q todo tests scripts`; `NO DEP FILES`. No orphaned `python -m todo` processes and no leftover `/tmp/todo-check-*` directories after passing, failing or inverted runs.

**`_checklib` API the four remaining check-script items build on** (as committed, each probed against the running app, not merely written):

- `expect(cond, msg)`, `checks()`, `summary(name)`, `run_checks(name, func)`, `inverted()`, `CheckFailed`. `run_checks` catches `CheckFailed`, prints `<name>: <msg>` to stderr, returns 1, and prints the tally only when every check held. End a script with `sys.exit(ck.run_checks("<name>", checks))`.
- `serve(data_path=None, extra_env=None, args=())` context manager → a ready `Server`. Default is a fresh `todo.json` in a temp dir removed on exit; pass `data_path` to keep the file across two spawns — probed, `[{'id': 1, 'done': True, 'text': 'alpha'}]` before and after a restart, which is i_12c3e7401569's whole shape. `args` appends extra CLI flags, `extra_env` overrides environment.
- `Server` carries `.host`, `.port`, `.base_url`, `.data_path`, `.proc`; methods `.get(path)`, `.post(path, fields=None, body=None, content_type=None)`, `.view(status)`, `.request(method, path, ...)`, `.wait_ready()`.
- `Response` subclasses `tuple`, so `status, body = server.get("/")` works while `.status`, `.body`, `.location`, `.headers` stay available. Built on `http.client`, so a 303 is returned raw — `urllib.request` would follow it and report the target's 200.
- `post(body=...)` sends a literal body for what `urlencode` would sanitise. Probed live: `text=%E2%2&id=%%%` → 303, empty body → 303, unknown GET and POST → 404, 2 MiB body → 413, page still 200 afterwards. i_a278ddc33dc0's assertions can be written straight against these.
- Page readers: `tasks(body)` → `[{'id': int, 'done': bool, 'text': str}]` in render order, text left HTML-escaped **as served** so i_114ff14d906a can assert escaping and round-trip it through `html.unescape`; plus `ids(body)`, `texts(body)`, `view_url(status)`.
- Constants worth reusing rather than re-deriving: `REPO_ROOT`, `INVERT_ENV`, `STARTUP_TIMEOUT`, `READY_TIMEOUT`, `SHUTDOWN_TIMEOUT`, `HTTP_TIMEOUT`, `FORM_TYPE`.
- Plain `import _checklib` is correct: running `python scripts/x_check.py` puts `scripts/` first on `sys.path`, and `stdlib_check.py`'s recursive `local_names` already treats `_checklib` as local, so the stdlib scan stays clean.

**e2e coverage, for i_fb7984fd4931 and the closeout:** 37 checks — fresh list empty; add (303, `Location: /`, task appears, starts active); bystander task and insertion order; edit (new text present, old text absent from the entire body, count and id unchanged, bystander untouched); toggle done with `status=done` (303 to `/?status=done`, done view holds exactly that task, active view holds only the bystander, full list still 2); toggle back with no `done` field (flip path, done view empty, nothing marked done); delete (count 2→1, id gone, text absent from the page, bystander survives).

Item i_44551e632817 is done and can move to satisfied. Next up by deps are **i_12c3e7401569** (`scripts/persistence_check.py`), **i_45a43ef7b76c** (`scripts/filter_check.py`), **i_a278ddc33dc0** (`scripts/robustness_check.py`) and **i_114ff14d906a** (`scripts/escaping_check.py`) — all four depend only on i_6b0c5d028065 and this item, so any order works. Each must print `<name> checks: <N>` and invert under `TODO_CHECK_INVERT=1`; the HTTP surface they need is recorded under i_6b0c5d028065 above.
## 2026-07-30 — i_44551e632817 — Add `scripts/_checklib.py` — an `expect(cond, msg)` that counts every check and, when env `TODO_CHECK_INVERT=1` is set, raises on conditions that are true (so any check script can be driven to fail through the identical assertion path); a context manager that spawns `python -m todo` on a free port with `TODO_DB` pointed at a fresh temp data file and waits for readiness; urllib GET/POST-form helpers returning (status, body) without following redirects blindly; and a `summary(name)` printing '<name> checks: <N>' — then add `scripts/e2e_check.py` which, over real HTTP with plain form POSTs and no JS, adds a task and asserts it appears, edits it and asserts the new text appears and the old does not, toggles it done and asserts it is in the done view, toggles it back, deletes it and asserts the task count drops by one and the text is gone, exiting non-zero on any failed check.

**COMMIT NOTE for i_44551e632817 — committed, tree clean**

Two commits on `master`, following the run's convention (`r_f0d47e59d627: ` subject, prose body, `Co-Authored-By` trailer):
- `de04080` `r_f0d47e59d627: acceptance check harness and end-to-end check` — exactly the 2 staged files, +485/-0 (`scripts/_checklib.py` +353, `scripts/e2e_check.py` +132). Nothing swept in; `scripts/__pycache__` is gitignored and stayed out.
- `1f80876` `r_f0d47e59d627: devlog note for i_44551e632817` — the DEVLOG entry, matching the run's separate-devlog-commit pattern.

The code commit's body records what the code alone doesn't say: why inversion flips rather than skips the condition, why the `CheckFailed` message avoids the `checks: <N>` shape, why the startup line is read on a daemon thread behind a timeout, why `http.client` replaces `urllib.request` (it follows the 303 and reports the target's 200), and why the e2e script uses a bystander task and disjoint edit texts.

Post-commit re-verify from the committed tree, all green: item verify `e2e checks: 37`, exit 0; `TODO_CHECK_INVERT=1` → `e2e: inverted check 1 held: GET / serves the list`, exit 1, output not matching `checks: (\d+)`; `stdlib_check: 8 files scanned, 0 violations`; `compileall -q todo tests scripts`; `NO DEP FILES`. `git status` empty. Tracked tree is the 5 harness/doc files plus 8 source files — no dependency-declaring file anywhere.

Item i_44551e632817 is done and can move to satisfied. Next up by deps are **i_12c3e7401569** (`scripts/persistence_check.py`), **i_45a43ef7b76c** (`scripts/filter_check.py`), **i_a278ddc33dc0** (`scripts/robustness_check.py`) and **i_114ff14d906a** (`scripts/escaping_check.py`) — all four depend only on i_6b0c5d028065 and this item, so any order works.

The `_checklib` API they build on is recorded in full in DEVLOG under this item; in brief:
- `expect(cond, msg)`, `checks()`, `summary(name)`, `run_checks(name, func)`, `inverted()`, `CheckFailed`. End a script with `sys.exit(ck.run_checks("<name>", checks))` — it prints `<name>: <msg>` to stderr and returns 1 on failure, and prints the tally only when every check held.
- `serve(data_path=None, extra_env=None, args=())` → ready `Server`; default data file is a temp file removed on exit, pass `data_path` to keep it across two spawns (probed: done state survived a restart — that's i_12c3e7401569's whole shape).
- `Server.get/post/view/request`, `Response` as a tuple subclass so `status, body = server.get("/")` works while `.location`/`.headers` stay available; 303s returned raw. `post(body=...)` sends a literal body — probed live: malformed percent-escapes → 303, empty body → 303, unknown GET/POST → 404, 2 MiB → 413, page still 200 after, which covers i_a278ddc33dc0's assertions directly.
- Page readers `tasks(body)` → `[{'id', 'done', 'text'}]` in render order with text left escaped **as served** (so i_114ff14d906a can assert escaping and round-trip via `html.unescape`), plus `ids()`, `texts()`, `view_url(status)`.
- Plain `import _checklib` is correct and stays clean under `stdlib_check.py`.


## 2026-07-30 — i_12c3e7401569 — Add `scripts/persistence_check.py`: start the server against a temp data file, add two tasks over HTTP and mark one done, shut the server down fully, start it again against the same data file, and assert the task set and each task's done state after restart equal what was recorded before shutdown (and that the count is unchanged), using `_checklib.expect` so `TODO_CHECK_INVERT=1` inverts every check.

**COMMIT NOTE for i_12c3e7401569 — committed, tree clean**

`3e73c63` `r_f0d47e59d627: restart persistence check` — exactly the one staged file, +181/-0 (`scripts/persistence_check.py`). Nothing else swept in; `scripts/__pycache__` is gitignored and stayed out. Message follows the run's convention (`r_f0d47e59d627: ` subject, prose body, `Co-Authored-By` trailer, matching `de04080`). The body records what the code alone doesn't say: why the tempdir is script-owned rather than `serve()`'s, why the exit status is only checked for "no longer running" (`serve()` terminates it, so it is `-SIGTERM`), the anti-vacuity guards on the recorded snapshot, the on-disk JSON comparison that rules out a stray default `./todo.json`, the five-way post-restart comparison, and the five data-file mutations that were each caught by the check meant to catch them.

Post-commit re-verify from the committed tree, all green: item verify `persistence checks: 30`, exit 0 (30 on each of several consecutive runs); `TODO_CHECK_INVERT=1` → `persistence: inverted check 1 held: the first server serves the list`, exit 1, output not matching `checks: (\d+)`; `stdlib_check: 9 files scanned, 0 violations`; `compileall -q todo tests scripts`; `NO DEP FILES`; both check scripts in the closeout's sequence shape (`e2e checks: 37`, `persistence checks: 30`). `git status` empty. No orphaned `python -m todo` processes, no leftover `/tmp/todo-persist-*` or `/tmp/todo-check-*` directories, and no stray `todo.json` in the repo root after passing, failing or inverted runs.

**Shape of the check, for the closeout and the remaining check scripts:** three stages over one script-owned tempdir (`tempfile.mkdtemp` + `shutil.rmtree` in a `finally`, since `ck.serve(data_path=…)` deliberately does no cleanup of a caller-supplied path).
- `record_state` — first spawn: fresh list empty, both tasks added (303 each), insertion order asserted, first task toggled done, `ck.tasks()` snapshotted; then three anti-vacuity guards on the snapshot itself (exactly 2 tasks, `{done_id: True, active_id: False}`, both texts in order).
- `check_shutdown` — `proc.poll() is not None`, nothing answers on the old port, data file exists and is non-empty, and its JSON contents match the texts, order, count and done flags the page showed; the data file is the only file in its directory (an interrupted atomic write would leave a `.todo-*.tmp` sibling).
- `check_restart` — second spawn on the same file: pid asserted different, then count, id set, ordered texts, `{id: done}` mapping and whole-list equality; then the done/active views hold exactly the right restored task each, and the restored done task is toggled and observed to flip (proving reloaded ids are addressable, not merely rendered).

**Two caveats worth carrying forward:** the check's task texts (`"file a tax return 3e8b"`, `"call the dentist 5a17"`) are deliberately free of HTML-special characters, because `ck.tasks()` returns text still escaped as served — asserting on escaping is i_114ff14d906a's job. And the "nothing serves on the first server's port after shutdown" check has a theoretical flake if the OS reassigns that ephemeral port inside the check window; it held on every run here, and the harder shutdown claim (`poll() is not None`) does not depend on it.

Item i_12c3e7401569 is done and can move to satisfied. Next up by deps are **i_45a43ef7b76c** (`scripts/filter_check.py`), **i_a278ddc33dc0** (`scripts/robustness_check.py`) and **i_114ff14d906a** (`scripts/escaping_check.py`) — any order; each must print `<name> checks: <N>` and invert under `TODO_CHECK_INVERT=1`. The `_checklib` API they build on is recorded under i_44551e632817 above, and the HTTP surface under i_6b0c5d028065.
## 2026-07-30 — i_12c3e7401569 — Add `scripts/persistence_check.py`: start the server against a temp data file, add two tasks over HTTP and mark one done, shut the server down fully, start it again against the same data file, and assert the task set and each task's done state after restart equal what was recorded before shutdown (and that the count is unchanged), using `_checklib.expect` so `TODO_CHECK_INVERT=1` inverts every check.

Committed and re-verified clean.

---

**COMMIT NOTE for i_12c3e7401569 — committed, tree clean**

Two commits on `master`, following the run's convention (`r_f0d47e59d627: ` subject, prose body, `Co-Authored-By` trailer, matching `de04080` / `1f80876`):
- `3e73c63` `r_f0d47e59d627: restart persistence check` — exactly the one staged file, +181/-0 (`scripts/persistence_check.py`). Nothing else swept in; `scripts/__pycache__` is gitignored and stayed out.
- `a96ee40` `r_f0d47e59d627: devlog note for i_12c3e7401569` — the DEVLOG entry, matching the run's separate-devlog-commit pattern.

The code commit's body records what the code alone doesn't say: why the tempdir is script-owned rather than `serve()`'s, why the exit status is only checked for "no longer running" (`serve()` terminates it, so it is `-SIGTERM`), the anti-vacuity guards on the recorded snapshot, the on-disk JSON comparison that rules out the state having gone to a stray default `./todo.json`, the five-way post-restart comparison, and the five data-file mutations that were each caught by the check meant to catch them.

**Post-commit re-verify from the committed tree, all green:** item verify `persistence checks: 30`, exit 0 (30 on each of 4 consecutive runs); negative control `TODO_CHECK_INVERT=1` → `persistence: inverted check 1 held: the first server serves the list`, exit 1, output not matching the item's `assertion_regex` `checks: (\d+)`; `stdlib_check: 9 files scanned, 0 violations`; `compileall -q todo tests scripts`; `NO DEP FILES`; both check scripts in the closeout's sequence shape (`e2e checks: 37`, `persistence checks: 30`, `BOTH CHECK SCRIPTS OK`). `git status` is empty. No orphaned `python -m todo` processes, no leftover `/tmp/todo-persist-*` or `/tmp/todo-check-*` directories, no stray `todo.json` in the repo root.

Tracked tree is the 5 harness/doc files plus 9 source files — no dependency-declaring file anywhere.

Item i_12c3e7401569 is done and can move to satisfied. **Next up by deps** are i_45a43ef7b76c (`scripts/filter_check.py`), i_a278ddc33dc0 (`scripts/robustness_check.py`) and i_114ff14d906a (`scripts/escaping_check.py`) — all three depend only on i_6b0c5d028065 and i_44551e632817, so any order works. Each must print `<name> checks: <N>` and invert under `TODO_CHECK_INVERT=1`.

Two things carried forward for those items, recorded in DEVLOG under this item: this check's task texts are deliberately free of HTML-special characters because `ck.tasks()` returns text still escaped as served — asserting on escaping belongs to i_114ff14d906a. And `persistence_check.py`'s "nothing serves on the first server's port after shutdown" assertion has a theoretical flake if the OS reassigns that ephemeral port inside the check window; it held on every run here, and the harder shutdown claim (`poll() is not None`) does not depend on it. The `_checklib` API the remaining scripts build on is recorded under i_44551e632817, and the HTTP surface under i_6b0c5d028065.


## 2026-07-30 — i_45a43ef7b76c — Add `scripts/filter_check.py`: over HTTP add several tasks, mark a strict subset done, then fetch the all/active/done views and assert the done view contains exactly the done subset, the active view exactly the rest, neither view contains any task belonging to the other, and the active plus done counts equal the all count — all via `_checklib.expect`.

**COMMIT NOTE for i_45a43ef7b76c — committed, tree clean**

Two commits on `master`, following the run's convention (`r_f0d47e59d627: ` subject, prose body, `Co-Authored-By` trailer, matching `3e73c63` / `a96ee40`):
- `a289525` `r_f0d47e59d627: filter view partition check` — exactly the one staged file, +183/-0 (`scripts/filter_check.py`). Nothing else swept in; `scripts/__pycache__` is gitignored and stayed out.
- the DEVLOG entry in its own commit, matching the run's separate-devlog-commit pattern.

The code commit's body records what the code alone doesn't say: why the done subset is two non-adjacent interior tasks, why the anti-vacuity guards precede every partition claim, why cross-view absence is asserted against the whole response body rather than only the parsed rows (the edit form's `value=` renders each text a second time), why the nav counts are read as an independent second source, why the closing untoggle is there, and the five mutations that were each caught.

**Post-commit re-verify from the committed tree, all green:** item verify `filter checks: 52`, exit 0 (52 on each of several consecutive runs); negative control `TODO_CHECK_INVERT=1` → `filter: inverted check 1 held: GET / serves the list`, exit 1, output not matching the item's `assertion_regex` `checks: (\d+)`; `stdlib_check: 10 files scanned, 0 violations`; `compileall -q todo tests scripts`; `NO DEP FILES`; siblings unaffected (`e2e checks: 37`, `persistence checks: 30`). `git status` empty. No orphaned `python -m todo` processes, no leftover `/tmp/todo-check-*` or `/tmp/todo-mutate-*` directories, no stray `todo.json` in the repo root.

Tracked tree is the 5 harness/doc files plus 10 source files — no dependency-declaring file anywhere.

**Shape of the check, for the closeout and the remaining check scripts:** one `ck.serve()`, no script-owned tempdir (unlike the persistence check, which needs the data file to outlive its first server).
- Build state — five distinct non-substring texts added (303 each), insertion order / all-active / distinct-ids asserted, then indexes 1 and 3 toggled done. Three anti-vacuity guards on the subset: non-empty, strictly smaller than the list, some tasks left active.
- All view — count, insertion order preserved across the toggles, exactly the toggled ids marked done, and the bare path serving a byte-identical page to `?status=all`.
- Done and active views — id set equals the expected set, no duplicates, every row's `done` flag consistent with its view, insertion order preserved within the view.
- Disjointness — asserted on parsed row ids and, per task, on whole-body text absence in both directions.
- Sums — `len(active) + len(done) == len(all)`, the union of the two id sets equals the all view's, and the same three counts read off the `<nav class="filters">` links (`>All (5)<` style, regex `>(All|Active|Done) \((\d+)\)<`), asserted equal on all three views.
- Change tracking — one untoggle, asserting the task leaves the done view, joins the active view, the views stay disjoint, the sums still hold and the all count is unchanged.

**Mutation evidence** (throwaway `git archive` copy, app broken five ways, each caught by the assertion meant to catch it): done view unfiltered → check 22; active view leaking one done task → check 27; nav active count miscomputed → check 44; `set_done` unable to un-done → check 48; done view dropping its last row → check 22.

**Caveat carried forward:** this check's task texts are deliberately free of HTML-special characters, because `ck.tasks()` returns text still escaped as served — asserting on escaping is i_114ff14d906a's job.

Item i_45a43ef7b76c is done and can move to satisfied. **Next up by deps** are i_a278ddc33dc0 (`scripts/robustness_check.py`) and i_114ff14d906a (`scripts/escaping_check.py`) — both depend only on i_6b0c5d028065 and i_44551e632817, so either order works. Each must print `<name> checks: <N>` and invert under `TODO_CHECK_INVERT=1`. The `_checklib` API they build on is recorded under i_44551e632817, and the HTTP surface under i_6b0c5d028065.
## 2026-07-30 — i_45a43ef7b76c — Add `scripts/filter_check.py`: over HTTP add several tasks, mark a strict subset done, then fetch the all/active/done views and assert the done view contains exactly the done subset, the active view exactly the rest, neither view contains any task belonging to the other, and the active plus done counts equal the all count — all via `_checklib.expect`.

COMMIT complete — item i_45a43ef7b76c is committed, re-verified from the committed tree, and `git status` is empty.

**Note for the next step:**

Two commits on `master`, following the run's convention (`r_f0d47e59d627: ` subject, prose body, `Co-Authored-By` trailer, matching `3e73c63`/`a96ee40`):
- `a289525` `r_f0d47e59d627: filter view partition check` — exactly the one staged file, +183/-0 (`scripts/filter_check.py`). Nothing else swept in; `scripts/__pycache__` is gitignored and stayed out.
- `4affc77` `r_f0d47e59d627: devlog note for i_45a43ef7b76c` — the DEVLOG entry, matching the run's separate-devlog-commit pattern.

The code commit's body records what the code alone doesn't say: why the done subset is two non-adjacent interior tasks, why the anti-vacuity guards precede every partition claim, why cross-view absence is asserted against the whole response body rather than only the parsed rows (the edit form's `value=` renders each text a second time), why the nav counts are read as an independent second source, why the closing untoggle is there, and the five mutations that were each caught.

Post-commit re-verify, all green: item verify `filter checks: 52`, exit 0; negative control `TODO_CHECK_INVERT=1` → `filter: inverted check 1 held: GET / serves the list`, exit 1, output not matching the item's `assertion_regex` `checks: (\d+)`; siblings unaffected (`e2e checks: 37`, `persistence checks: 30`); `stdlib_check: 10 files scanned, 0 violations`; `compileall -q todo tests scripts`; `NO DEP FILES`. Tracked tree is the 5 harness/doc files plus 10 source files. No orphaned `python -m todo` processes, no leftover `/tmp/todo-*` dirs, no stray `todo.json` in the repo root.

Item i_45a43ef7b76c can move to satisfied. Next up by deps are **i_a278ddc33dc0** (`scripts/robustness_check.py`) and **i_114ff14d906a** (`scripts/escaping_check.py`) — both depend only on i_6b0c5d028065 and i_44551e632817, so either order works. Each must print `<name> checks: <N>` and invert under `TODO_CHECK_INVERT=1`; the `_checklib` API is recorded in DEVLOG under i_44551e632817 and the HTTP surface under i_6b0c5d028065.

One caveat carried forward: this check's texts are deliberately free of HTML-special characters because `ck.tasks()` returns text still escaped as served — asserting on escaping is i_114ff14d906a's job. Also worth reusing there: `i_a278ddc33dc0`'s assertions were already probed live during i_44551e632817 (malformed percent-escapes → 303, empty body → 303, unknown GET/POST → 404, 2 MiB → 413, page still 200 after), so they can be written straight against `ck.Server.post(body=...)` rather than re-derived.


## 2026-07-30 — i_a278ddc33dc0 — Add `scripts/robustness_check.py`: assert GET of an unknown path returns 404, POST to an unknown path is not a 5xx, POST /add with a missing field and with empty/whitespace-only text returns 4xx or 3xx (never 5xx) and does not create a task, toggle/edit/delete with a nonexistent or non-numeric id returns 4xx or 3xx (never 5xx), an over-long text and text with odd unicode/percent-encoding do not 5xx, and the server still serves GET / with 200 afterwards — all via `_checklib.expect`.

**COMMIT NOTE for i_a278ddc33dc0 — committed, tree clean**

Two commits on `master`, following the run's convention (`r_f0d47e59d627: ` subject, prose body, `Co-Authored-By` trailer, matching `a289525` / `4affc77`):
- `399323b` `r_f0d47e59d627: robustness and bad-input check` — exactly the one staged file, +316/-0 (`scripts/robustness_check.py`). Nothing else swept in; `scripts/__pycache__` is gitignored and stayed out.
- the DEVLOG entry in its own commit, matching the run's separate-devlog-commit pattern.

**Post-commit re-verify from the committed tree, all green:** item verify `robustness checks: 169`, exit 0, ~0.3s (169 on each of several consecutive runs); negative control `TODO_CHECK_INVERT=1` → `robustness: inverted check 1 held: GET / serves the list`, exit 1, output not matching the item's `assertion_regex` `checks: (\d+)`; siblings unaffected (`e2e checks: 37`, `persistence checks: 30`, `filter checks: 52`); `stdlib_check: 11 files scanned, 0 violations`; `compileall -q todo tests scripts`; `NO DEP FILES`. `git status` empty. No orphaned `python -m todo` processes, no leftover `/tmp/todo-check-*` or `/tmp/todo-mutate-*` directories, no stray `todo.json` in the repo root.

Tracked tree is the 5 harness/doc files plus 11 source files — no dependency-declaring file anywhere.

**Shape of the check**, in the item's clause order, one `ck.serve()` throughout:
- Keepers — two tasks, one toggled done, asserted present with exactly one done before the first hostile request. `state_of(server)` returns the `{id: (text, done)}` the all view shows and is the snapshot every "nothing changed" claim compares against.
- Unknown GET — 7 paths at 404 (`/nope`, `/nope/deeper`, `/add` fetched with GET, `/static/app.css`, `/favicon.ico`, `/%ZZ`, `/../etc/passwd`), the 404 body asserted to be a readable page with a link back, and 4 paths that must still serve 200 (`/`, `/index.html`, `?status=active`, `?status=bogus`) so the section cannot pass on a server that 404s everything.
- Unknown POST — 4 paths (`/nope`, `/Add`, `/add/`, `/toggle/x`; routing is case- and slash-exact), each asserted 404 specifically as well as non-5xx, plus a distinctive `PHANTOM` text asserted absent from the page afterwards.
- Blank `/add` — 5 shapes: empty body, no `text` field, `text=`, whitespace-only text, percent-encoded whitespace. Followed by the snapshot, the count, and "no task with blank or whitespace-only text exists".
- Unusable ids — `BAD_CALLS` (5 route/field shapes) × `BAD_IDS` (7), each request followed by **its own** snapshot check, then the same 5 shapes with the `id` field removed entirely, then `SENTINEL` asserted absent from the whole body (the edit form's `value=` renders each text a second time).
- Over-long — a 200 kB text accepted at 303, served back whole, then deleted again; separately a 2 MiB body refused as 413 with the list still serving after it.
- Odd unicode and broken escapes — 8 literal bodies (`text=%zz%2`, `text=%`, `text=%C3`, `text=%FF%FE`, `text=%E2%28%A1`, `text=%ED%A0%BD`, `text=a%0Ab`, `%00=%01`), each followed by a 200 on `/`; then 7 awkward-but-legal texts (astral, combining sequence, bidi override, NUL, NBSP, U+2028, BEL) asserted to come back exactly as submitted; then the data file re-read and asserted to still be a JSON list holding exactly the tasks being served.
- Still working — all three views at 200, then a real add/edit/toggle/delete round trip, then the sweep: 66 hostile requests recorded, statuses only `{303, 404, 413}`, none ≥ 500.

**Mutation evidence** (throwaway `git archive HEAD` copy with the new script copied in; app broken nine ways, each caught by the check meant to catch it): unknown GET path serving the list → check 9; unknown POST answering 500 → 21; the blank guard dropped in both handler and store → 36; `store._find` falling back to the first task on a junk id → 40; `MAX_BODY_BYTES` raised to 8 MiB → 127; rendered text truncated to 50 characters → 123; `store.edit` not writing the new text → 164; form fields percent-decoded as latin-1 → 153; the `/index.html` alias dropped → 18.

**Three findings worth carrying forward, none of them visible in the code:**
1. **The bad-id state check has to be per request, not per route group.** A first draft checked the snapshot once per route and the `_find`-fallback mutation *passed*: only four of the seven bad ids are ones `int()` rejects, so four stray flips of the same task cancel out, and `done=1` against an already-done keeper is invisible either way. Hence `BAD_CALLS` carries `done=1` *and* `done=0`, and every single request gets its own snapshot.
2. **Two mutations that look damning are no-ops** — useful negative knowledge about the app's structure. Mutating `store._clean` alone changes nothing, because `_post_add`'s own blank guard returns before the store is ever called. Mutating `_read_form`'s `body.decode(...)` alone changes nothing either, because a urlencoded body is pure ASCII: the escapes are resolved later by `parse_qs`'s `encoding=`, which is what a unicode mutation has to target.
3. **`' 1 '` and `'+1'` are valid ids, not junk.** `int()` accepts both (as it does non-ASCII decimal digits), so they address task 1; a probe using `' 1 '` silently deleted the keeper it was meant to leave alone. `BAD_IDS` excludes them with a comment saying why.

**Caveat carried forward:** this script's texts avoid `&<>"'` for the same reason the filter check's do — `ck.tasks()` returns text still escaped as served, so asserting on escaping is i_114ff14d906a's job.

Item i_a278ddc33dc0 is done and can move to satisfied. **Next up by deps** is i_114ff14d906a (`scripts/escaping_check.py`), the last of the five check scripts; it depends only on i_6b0c5d028065 and i_44551e632817, both long satisfied. It must print `escaping checks: <N>` and invert under `TODO_CHECK_INVERT=1`. Useful groundwork already recorded: the `_checklib` API under i_44551e632817, the HTTP surface under i_6b0c5d028065, and the escaping-specific facts under this item and i_45a43ef7b76c — `_render_task` puts every task text through `html.escape` in two places (the visible `<span class="text">` and the edit form's `value=`), and `ck.tasks()` deliberately returns it still escaped, which is exactly what makes a round-trip assertion (`html.unescape(served) == submitted`) possible.
## 2026-07-30 — i_a278ddc33dc0 — Add `scripts/robustness_check.py`: assert GET of an unknown path returns 404, POST to an unknown path is not a 5xx, POST /add with a missing field and with empty/whitespace-only text returns 4xx or 3xx (never 5xx) and does not create a task, toggle/edit/delete with a nonexistent or non-numeric id returns 4xx or 3xx (never 5xx), an over-long text and text with odd unicode/percent-encoding do not 5xx, and the server still serves GET / with 200 afterwards — all via `_checklib.expect`.

COMMIT complete — item i_a278ddc33dc0 is committed, re-verified from the committed tree, and `git status` is empty.

**Note for the next step:**

Two commits on `master`, following the run's convention (`r_f0d47e59d627: ` subject, prose body, `Co-Authored-By` trailer, matching `a289525`/`4affc77`):
- `399323b` `r_f0d47e59d627: robustness and bad-input check` — exactly the one staged file, +316/-0 (`scripts/robustness_check.py`). Nothing else swept in; `scripts/__pycache__` is gitignored and stayed out.
- `9e37c4f` `r_f0d47e59d627: devlog note for i_a278ddc33dc0` — the DEVLOG entry, matching the run's separate-devlog-commit pattern.

The code commit's body records what the code alone doesn't say: why two keeper tasks (one done) precede every hostile request, why the served paths are asserted 200 alongside the 404s, why the bad-id state check is per request rather than per route, why `' 1 '`/`'+1'` are excluded from `BAD_IDS`, why the malformed bodies bypass `urlencode`, why the over-long text is 200 kB while the cap is tested separately at 2 MiB, and the nine mutations that were each caught.

Post-commit re-verify, all green: item verify `robustness checks: 169`, exit 0, stable across three consecutive runs from a `git archive HEAD` copy; negative control `TODO_CHECK_INVERT=1` → `robustness: inverted check 1 held: GET / serves the list`, exit 1, output not matching the item's `assertion_regex` `checks: (\d+)`; siblings unaffected (`e2e checks: 37`, `persistence checks: 30`, `filter checks: 52`); `stdlib_check: 11 files scanned, 0 violations`; `compileall -q todo tests scripts`; `NO DEP FILES`. Tracked tree is the 5 harness/doc files plus 11 source files. No orphaned `python -m todo` processes, no leftover `/tmp/todo-*` dirs, no stray `todo.json` in the repo root; scratch files under `/tmp` removed.

One process note: the DEVLOG append initially landed in `scripts/DEVLOG.md` because the shell's working directory was still `scripts/` from an earlier command. Caught before staging anything — the stray file was moved into the real `DEVLOG.md` and deleted, and it never entered a commit. Use absolute paths for `>>` appends.

Item i_a278ddc33dc0 can move to satisfied. Next up by deps is **i_114ff14d906a** (`scripts/escaping_check.py`), the last of the five check scripts; it depends only on i_6b0c5d028065 and i_44551e632817, both long satisfied. It must print `escaping checks: <N>` and invert under `TODO_CHECK_INVERT=1`. Groundwork already in DEVLOG: the `_checklib` API under i_44551e632817, the HTTP surface under i_6b0c5d028065, and the escaping facts under this item and i_45a43ef7b76c — `_render_task` puts every task text through `html.escape` in two places (the visible `<span class="text">` and the edit form's `value=`), and `ck.tasks()` deliberately returns text still escaped, which is what makes a `html.unescape(served) == submitted` round-trip assertion possible. After that item, the remaining checklist work is the closeout item (i_...) whose verify runs all five check scripts in sequence, plus the still-empty `tests/` suite and the README.


## 2026-07-30 — i_114ff14d906a — Add `scripts/escaping_check.py`: add a task whose text contains script/markup and attribute-breaking characters, then assert the served page does not contain the raw injected markup, does contain its escaped form, that the escaped text unescapes back to exactly the submitted text (round trip), and that the same holds after editing a task to another markup payload and in the filtered views — all via `_checklib.expect`.

**COMMIT NOTE for i_114ff14d906a — committed, tree clean**

Two commits on `master`, following the run's convention (`r_f0d47e59d627: ` subject, prose body, `Co-Authored-By` trailer, matching `4affc77` / `399323b`):
- `1a742e9` `r_f0d47e59d627: HTML-escaping check` — exactly the one staged file, +329/-0 (`scripts/escaping_check.py`). Nothing else swept in; `scripts/__pycache__` is gitignored and stayed out.
- the DEVLOG entry in its own commit, matching the run's separate-devlog-commit pattern.

**Post-commit re-verify from the committed tree** (`git archive HEAD` into a throwaway dir), all green: item verify `escaping checks: 264`, exit 0, ~0.5s, 264 on each of three consecutive runs; negative control `TODO_CHECK_INVERT=1` → `escaping: inverted check 1 held: GET / serves the list`, exit 1, output not matching the item's `assertion_regex` `checks: (\d+)`; siblings unaffected (`e2e checks: 37`, `persistence checks: 30`, `filter checks: 52`, `robustness checks: 169`) and the closeout item's five-script sequence prints `ALL CHECK SCRIPTS OK`; `stdlib_check: 12 files scanned, 0 violations`; `compileall -q todo tests scripts`; `NO DEP FILES`. `git status` empty. No orphaned `python -m todo` processes, no leftover `/tmp/todo-check-*` or `/tmp/mut*` directories, no stray `todo.json` in the repo root.

Tracked tree is the 5 harness/doc files plus 12 source files — the five check scripts are now all present, `tests/` is still just `__init__.py`, and there is no README yet.

**Shape of the check**, in the item's clause order, one `ck.serve()` throughout. Three helpers carry every claim so each page is checked the same way: `expect_escaped(body, where, entry)` (raw absent, escaped present, escaped count exactly 2, the payload's literal fragments present, its plain marker present, round trip off the parsed row, round trip off the edit form's `value=`), `expect_absent(...)` (raw, escaped and marker all absent) and `expect_no_raw_tags(...)` (no `<script`, `<img`, `<svg`, `<iframe`, `<!--` anywhere).
- Fixtures first — each payload asserted to contain characters escaping actually changes, to have no outer whitespace for `store._clean` to strip, to carry a marker escaping leaves alone, to be reversibly escapable at all, and to have a marker distinct from every other payload's.
- Five payloads, one per failure mode: a script element with double quotes inside it; a quote-only attribute breakout with no tag at all; mixed markup with a bare apostrophe, an ampersand, `</span></li>`, an `<img onerror=>` and a literal `&amp;`; text that already looks fully escaped; and an `<svg onload=...><!-- & --></svg>` used only for the edit.
- List page — all four added payloads through `expect_escaped`, plus the `PLAIN` control asserted present *raw* and twice, plus the task count.
- On disk — the data file read as JSON, its text set asserted equal to the submitted payloads exactly, and no payload stored in its escaped form.
- After the edit — the old payload through `expect_absent`, the new one and the other three through `expect_escaped`, the count unchanged, and the edited row asserted to be the same id rather than a new task.
- The views — two payloads toggled done and two left active so neither view is empty; each view gets `expect_escaped` for its own payloads, `expect_absent` for the other's, `expect_no_raw_tags`, and a row count.
- Injection that does not go through a form field — `?status=` and `?filter=` carrying a script payload must serve 200 and not echo the value at all, not even escaped (the app normalises to a known filter); a markup-bearing path must 404 without echoing what was asked for.
- Final page — 200, no raw tags, all four live payloads still escaped and round-tripping, the replaced one still absent.

**Mutation evidence** (throwaway `git archive HEAD` copies with the new script copied in, one break at a time, 16 mutations): 15 caught, each by the check meant to catch it — label not escaped → check 32; edit `value=` unescaped → 32; `quote=False` → 38; escaped twice → 38; stored text unescaped before render → 55; the escaped form written to the store → 38; rendered text truncated → 38; done view leaking active tasks → 130; active view leaking done ones → 165; the add form echoing an unnormalised filter → 201; the 404 page echoing the path → 217; the 404 detail unescaped → 211; `/edit` a no-op → 85; the edit field's value blanked → 39; the raw text leaked into the toggle button's existing `title=` → 32.

**Three findings worth carrying forward, none of them visible in the code:**
1. **Two first-draft mutations were invalid and had to be rewritten.** Deleting the `value="%s"` attribute outright left a format string with a spare argument, so the handler raised and the page 400'd — the check "caught" it at the *serving* assertion, proving nothing about escaping. Injecting a brand-new `title=` on the `<span class="text">` defeated `ck.tasks()`'s row regex, so it was caught at the task count. Both were re-run as structure-preserving versions — blank the value, leak into the toggle button's `title=` that already exists — and only then did the intended assertions (the count-of-2 claim at 39, the tag markers at 32) do the catching. A mutation that breaks rendering does not test the check.
2. **Dropping `html.escape` from `_render_add_form` is a genuine no-op**, like the two no-ops recorded under i_a278ddc33dc0. `render_page` re-runs `normalise_status` before rendering, so the value at that call site is always `all`/`active`/`done`, with nothing escapable in it; the served bytes are identical for `/`, `/?status=active` and a markup-bearing `?status=`. Catching that call site at all requires *also* removing the normalisation, which is the mutation caught at 201. Useful negative knowledge about where the app's escaping actually matters.
3. **Handler-attribute names cannot be used as absence markers.** `&lt;img src=x onerror=alert(1)&gt;` is a correctly escaped, entirely safe rendering that still contains the substring `onerror=`; asserting `"onerror=" not in body` would fail against the working app. Absence is therefore only ever claimed about a whole raw payload or about a tag *opening*, where the `<` cannot survive escaping. `TAG_MARKERS` carries a comment saying so, since this is the obvious next thing someone would add.
## 2026-07-30 — i_114ff14d906a — Add `scripts/escaping_check.py`: add a task whose text contains script/markup and attribute-breaking characters, then assert the served page does not contain the raw injected markup, does contain its escaped form, that the escaped text unescapes back to exactly the submitted text (round trip), and that the same holds after editing a task to another markup payload and in the filtered views — all via `_checklib.expect`.

COMMIT complete — item i_114ff14d906a is committed, re-verified from the committed tree, and `git status` is empty.

**Note for the next step:**

Two commits on `master`, following the run's convention (`r_f0d47e59d627: ` subject, prose body, `Co-Authored-By` trailer, matching `4affc77`/`399323b`):
- `1a742e9` `r_f0d47e59d627: HTML-escaping check` — exactly the one staged file, +329/-0 (`scripts/escaping_check.py`). Nothing else swept in; `scripts/__pycache__` is gitignored and stayed out.
- `e5509cb` `r_f0d47e59d627: devlog note for i_114ff14d906a` — the DEVLOG entry, matching the run's separate-devlog-commit pattern.

The code commit's body records what the code alone doesn't say: why the round trip rather than a presence check is load-bearing (it fails against both under- and over-escaping), why each of the five payloads exists, why the escaped fragments are hard-coded alongside the `html.escape()` comparisons, why absence is only ever claimed about a whole raw payload or a tag opening and never about handler-attribute names, why presence/absence is asserted on raw body substrings rather than through `ck.tasks()`, the four vacuity guards (plain marker, count-of-2, the `PLAIN` control, the on-disk JSON check), and the 15 mutations each caught plus the one that is a genuine no-op.

Post-commit re-verify from a `git archive HEAD` copy, all green: item verify `escaping checks: 264`, exit 0, 264 on each of three consecutive runs; negative control `TODO_CHECK_INVERT=1` → `escaping: inverted check 1 held: GET / serves the list`, exit 1, output not matching the item's `assertion_regex` `checks: (\d+)`; siblings unaffected (`e2e 37`, `persistence 30`, `filter 52`, `robustness 169`) and the closeout item's five-script sequence prints `ALL CHECK SCRIPTS OK`; `stdlib_check: 12 files scanned, 0 violations`; `compileall -q todo tests scripts`; `NO DEP FILES`. Tracked tree is the 5 harness/doc files plus 12 source files. No orphaned `python -m todo` processes, no `/tmp/todo-*` or `/tmp/mut*` leftovers, no stray `todo.json`.

Item i_114ff14d906a can move to satisfied. That completes all five check scripts. **Remaining checklist work:** i_fb7984fd4931 (the stdlib-unittest suite — `tests/test_store.py` and `tests/test_http.py`, at least 8 tests, discoverable by `python -m unittest discover -s tests -t .`; `tests/` currently holds only `__init__.py`), i_8390774b5dc3, and then the closeout item whose verify runs all five check scripts, `compileall`, and the stdlib/no-dep-files sweep. There is still no README, which the goal requires.

Two things the test-suite item can reuse directly: the escaping facts under this item (`_render_task` escapes in exactly two places, so a task text appears twice per page; `html.unescape(served) == submitted` is the assertion that catches double-escaping) satisfy its "task text escaped" clause, and `todo.server.make_server` returns an unstarted server whose bound port is readable off `server.server_address`, which is what its "real loopback server on an ephemeral port" clause needs — no need to shell out to `python -m todo` the way `_checklib` does.



## 2026-07-30 — i_fb7984fd4931 — Write the stdlib-unittest suite: `tests/test_store.py` covering add/tasks/status-filter/set_done/edit/delete, JSON persistence across a fresh TaskStore on the same file, and missing/corrupt-file handling; and `tests/test_http.py` exercising the request handler over a real loopback server on an ephemeral port (GET / returns HTML, add, toggle done/undone, edit, delete, each filter view, persistence across a restarted server, unknown path 404, empty-field POST does not 500, task text escaped) — at least 8 tests total, discoverable by `python -m unittest discover -s tests -t .`, no third-party framework.

**COMMIT NOTE for i_fb7984fd4931 — committed, tree clean**

Two commits on `master`, following the run's convention (`r_f0d47e59d627: ` subject, prose body, `Co-Authored-By` trailer, matching `1a742e9` / `e5509cb`):
- `8dc9863` `r_f0d47e59d627: stdlib unittest suite for the store and the HTTP layer` — exactly the two staged files, +637/-0 (`tests/test_store.py`, `tests/test_http.py`). Nothing else swept in; `tests/__pycache__` is gitignored and stayed out, and `tests/__init__.py` was left as it was.
- the DEVLOG entry in its own commit, matching the run's separate-devlog-commit pattern.

**Post-commit re-verify from the committed tree** (`git archive HEAD` into a throwaway dir), all green: item verify `Ran 32 tests ... OK`, exit 0, ~8s, 32/OK on each of three consecutive runs; second verify prints `tests run: 32` (threshold is 8), exit 0; negative control `... | grep -q 'FAILED'` exits 1 as required. Siblings unaffected (`e2e checks: 37`, `persistence checks: 30`, `filter checks: 52`, `robustness checks: 169`, `escaping checks: 264`) and the closeout item's five-script sequence prints `ALL CHECK SCRIPTS OK`; `stdlib_check: 14 files scanned, 0 violations`; `compileall -q todo tests scripts`; `NO DEP FILES`. `git status` empty. No orphaned `python -m todo` processes, no leftover `/tmp/todo-mut-*` or `/tmp/todo-verify-*` directories, no stray `todo.json` in the repo root.

Tracked tree is the 5 harness/doc files plus 14 source files. `tests/` is now `__init__.py` plus the two suites; there is still no README, which is the next item and the last thing the goal requires beyond closeout.

**Shape of the suite** — 32 tests, 13 in `test_store.py` and 19 in `test_http.py`, every one of them getting a private `tempfile.TemporaryDirectory` in `setUp` so no test can see another's tasks and the repo's own gitignored `todo.json` is never touched.

`test_store.py`, five case classes: add (return value, insertion order, distinct ids), text stripping and blank rejection over `""`/spaces/tab-newline/`None`, `tasks()` returning copies a caller cannot use to mutate the store; the three status filters plus four unrecognised statuses falling back to all; `set_done` both directions, `edit` in place with a neighbour asserted untouched, `edit` rejecting blank, `delete` removing only the named task, and unknown or junk ids (`"abc"`, `""`, `None`, `"1.5"`) reported as `None`/`False` rather than raising; persistence across a fresh `TaskStore` on the same file after an add/edit/toggle/delete sequence, the on-disk shape (a JSON list whose records have exactly `created_at`/`done`/`id`/`text`), and no temp files left in the data directory; missing file, six corrupt-file cases (empty, truncated JSON, plain text, a JSON object, a JSON scalar, undecodable bytes) each loading as empty *and* then recovering on the next write, and a mixed file where the two usable records survive and the non-dict, id-less, unusable-id, blank-text and duplicate-id records are all dropped.

`test_http.py`, six case classes over an in-process `make_server(path, port=0)` served on a daemon thread: the list page's status, content type, doctype, title and empty list; unknown GET paths and an unknown POST endpoint as 404 with the server still healthy after; add/toggle/untoggle/implicit-flip/edit/delete each asserted through the served HTML rather than the store; `status=active` echoed into the 303 `Location` by all four mutating routes; the four filter views, the rendered `All (2)`/`Active (1)`/`Done (1)` counts and `aria-current`, and three unrecognised filters falling back to all; seven empty-or-missing-field POSTs plus a literally empty body, each asserted non-5xx and 3xx-or-4xx with the list unchanged, and five unknown or non-numeric ids likewise; escaping on add and after an edit, including the round trip `html.unescape(served) == submitted` and the raw text still stored unescaped in the JSON; and a restarted server on the same data file serving the same rows in the same order with the same done states, then still accepting an edit and still filtering.

**Mutation evidence** (throwaway `git archive HEAD` copies with one break applied at a time, 15 mutations, all 15 caught, each by the test meant to catch it): done filter returns everything → 3 failures led by `test_status_filters_select_the_right_tasks`; active filter returns everything → 2; `add` no longer strips → `test_add_strips_text_and_rejects_blank`; blank text accepted → 6; `_save` writes nothing → 10 failures and 1 error; corrupt file raises instead of loading empty → 4 errors in `test_corrupt_files_load_as_empty_rather_than_raising`; duplicate ids no longer deduped → `test_unusable_records_are_skipped_and_good_ones_kept`; `delete` removes the wrong task → 3; `edit` a no-op → 6; task text rendered unescaped → both escaping tests; unknown paths serving the list → 4 subtests of the 404 test; 303 changed to 302 → 12; `toggle` ignoring the requested state → `test_toggle_marks_a_task_done_and_back_again`; the status filter dropped from the redirect → `test_mutations_carry_the_status_filter_into_the_redirect`; the query status ignored so every view is all → 3.

**Four findings worth carrying forward, none of them visible in the code:**
1. **Two first-draft assertions were wrong about the app, not the other way round**, and both are now recorded as comments in `test_http.py`. Escaping does not remove the substring `onerror=` — `&lt;img src=x onerror=alert(1)&gt;` is a correct, safe rendering that still contains it — which is the same trap already recorded under i_114ff14d906a, hit again independently here; absence is now claimed only about the tag opening `<img` and the `">` breakout, whose `<` and `"` cannot survive escaping. And `/?status=all/extra` is path `/` with a junk query, so 200 is correct, not 404; the unknown-path test uses `/index.html/extra` instead. Anything that looks like a path but follows a `?` is a query.
2. **In-process `make_server` rather than a subprocess is the right call for unit tests, and it is not the same trade-off the check scripts made.** `scripts/_checklib.py` spawns `python -m todo` because acceptance checks want the real process, startup line and argument parsing; the unit tests want a stack trace pointing at the handler and a suite that finishes in 8s rather than paying process startup 19 times. Both matter, which is why the regex row parser is re-implemented in `tests/` rather than imported from `scripts/` — importing it would drag the subprocess machinery in, and `scripts/` is not a package anyway.
3. **Nothing asserts that ids are never reused, on purpose.** Within one process the high-water counter guarantees it, but the counter is rebuilt as `max(id)+1` at load, so a restart after deleting the newest task can legitimately hand that id out again. The test asserts the property that actually holds: a new id does not collide with the ids currently loaded. An obvious-looking "ids are never reused across a restart" test would be asserting a bug that is not there.
4. **The bad-input tests pin the contract, not the current choice.** They assert `status < 500` and then a 3xx-or-4xx class rather than one exact code, because the item's requirement is "does not 500 and creates nothing" while the handler's choice between bouncing back with a 303 and refusing with a 4xx is an implementation detail. The 303-specific assertions live in the lifecycle tests, where the redirect *is* the contract.
## 2026-07-30 — i_fb7984fd4931 — Write the stdlib-unittest suite: `tests/test_store.py` covering add/tasks/status-filter/set_done/edit/delete, JSON persistence across a fresh TaskStore on the same file, and missing/corrupt-file handling; and `tests/test_http.py` exercising the request handler over a real loopback server on an ephemeral port (GET / returns HTML, add, toggle done/undone, edit, delete, each filter view, persistence across a restarted server, unknown path 404, empty-field POST does not 500, task text escaped) — at least 8 tests total, discoverable by `python -m unittest discover -s tests -t .`, no third-party framework.

COMMIT complete — item i_fb7984fd4931 is committed, re-verified from the committed tree, and `git status` is empty.

**Note for the next step:**

Two commits on `master`, following the run's convention (`r_f0d47e59d627: ` subject, prose body, `Co-Authored-By` trailer, matching `1a742e9` / `e5509cb`):
- `8dc9863` `r_f0d47e59d627: stdlib unittest suite for the store and the HTTP layer` — exactly the two staged files, +637/-0 (`tests/test_store.py` 13 tests, `tests/test_http.py` 19 tests). Nothing else swept in; `tests/__pycache__` is gitignored and stayed out, and `tests/__init__.py` was left untouched.
- `9587621` `r_f0d47e59d627: devlog note for i_fb7984fd4931` — the DEVLOG entry in its own commit.

The code commit's body records what the code alone doesn't say: why the HTTP tests bind `make_server(port=0)` in-process instead of spawning `python -m todo` the way `_checklib` does, why each request opens its own connection and never follows redirects, why the row regex is re-implemented in `tests/` rather than imported from `scripts/`, why nothing asserts ids are never reused across a restart, and why the bad-input tests assert a status class rather than one exact code.

Post-commit re-verify from a `git archive HEAD` copy, all green: item verify `Ran 32 tests ... OK`, exit 0, ~8s, 32/OK on each of three consecutive runs; second verify prints `tests run: 32` (threshold 8), exit 0; negative control `... | grep -q 'FAILED'` exits 1 as required. Siblings unaffected (`e2e 37`, `persistence 30`, `filter 52`, `robustness 169`, `escaping 264`) and the closeout item's five-script sequence prints `ALL CHECK SCRIPTS OK`; `stdlib_check: 14 files scanned, 0 violations`; `compileall -q todo tests scripts`; `NO DEP FILES`. No `/tmp/todo-*` leftovers, no stray `todo.json`, no orphaned servers.

Mutation evidence: 15 one-at-a-time breaks applied to throwaway copies of the committed tree, all 15 caught by the test meant to catch each (filters, stripping, blank rejection, `_save`, corrupt-file tolerance, dedup, delete targeting, edit, escaping, 404 routing, 303-vs-302, toggle state, redirect filter, query status).

Two first-draft assertions were wrong about the app and were corrected in the tests, both now carrying comments: `onerror=` survives HTML escaping as a plain substring (same trap already recorded under i_114ff14d906a), and `/?status=all/extra` is path `/` with a junk query so 200 is correct.

Item i_fb7984fd4931 can move to satisfied. **Remaining checklist work:** i_8390774b5dc3 (README — the last content item; its verify greps for `unittest`, `port`, and `python -m todo`) and then the closeout item i_d6249ba9c406. For the README: the server runs as `python -m todo [--port PORT] [--host HOST] [--data PATH] [--verbose]`, defaults are port 8000, host 127.0.0.1 and `./todo.json`, `--port 0` picks a free port, the data file resolves `--data` → `$TODO_DB` → `$TODO_DATA` → `./todo.json`, tests run with `python -m unittest discover -s tests -t .` (32 tests, ~8s), and the acceptance checks are `python scripts/<name>_check.py` for e2e/persistence/filter/robustness/escaping, each printing `<name> checks: <N>` and invertible with `TODO_CHECK_INVERT=1`.


## 2026-07-30 — i_8390774b5dc3 — Write `README.md` at the repo root documenting the project, the exact working commands to run the server (`python -m todo --port <PORT>`, including the `--data`/`TODO_DB` data-file configuration and the default port and data path), how to run the test suite with `python -m unittest discover -s tests -t .`, how to run the `scripts/*_check.py` acceptance checks, and the stdlib-only / no-pip constraint.

`README.md`, 211 lines: what it is, requirements and the stdlib-only constraint,
running the server, the option table, data-file resolution, using the UI, the
route table, the on-disk format and persistence guarantees, the test command,
the acceptance checks, and the repo layout.

**Four things worth carrying forward:**

1. **`python` is not on the PATH here; only `python3` is.** The item statement
   and its verify both want the literal `python -m todo`, so the file is written
   in `python` throughout with an explicit note under Requirements to substitute
   `python3`. Every command in the README was executed as `python3` before being
   written down, including the ones the item did not ask for
   (`python -m unittest tests.test_store -v`, the five-script `for` loop, the
   `TODO_CHECK_INVERT=1` example, `--data` with a nonexistent parent directory).
   Anything downstream that copies a command out of the README must use
   `python3`.

2. **The store/HTTP test split is 16/16, not the 13/19 recorded under
   i_fb7984fd4931.** `python3 -m unittest tests.test_store -v` reports
   `Ran 16 tests`, and the total is 32 either way. The README cites only the
   total, so nothing in it depends on the split, but the earlier devlog figure is
   wrong and should not be quoted again.

3. **`ASSUMPTIONS.md` and the code disagree on the default data path, and the
   README now sides with the code.** ASSUMPTIONS.md says `./todo_data.json`;
   `server.DEFAULT_DATA_FILE` is `todo.json`. `.gitignore` covers both names, so
   nothing leaks either way, and ASSUMPTIONS.md was left untouched as outside
   this item's scope. Reconciling the two is an open follow-up: a reader who
   trusts ASSUMPTIONS.md will look for the wrong file.

4. **The no-pip constraint is documented in prose only, deliberately.** Adding
   even an empty `requirements.txt` or `pyproject.toml` to say "no dependencies"
   would break the closeout item's check, which asserts none of those five files
   exist. `scripts/stdlib_check.py` is what enforces the constraint; the README
   points at it rather than restating it as metadata.
## 2026-07-30 — i_8390774b5dc3 — Write `README.md` at the repo root documenting the project, the exact working commands to run the server (`python -m todo --port <PORT>`, including the `--data`/`TODO_DB` data-file configuration and the default port and data path), how to run the test suite with `python -m unittest discover -s tests -t .`, how to run the `scripts/*_check.py` acceptance checks, and the stdlib-only / no-pip constraint.

COMMIT complete. Item i_8390774b5dc3 is committed, re-verified from the committed tree, and `git status` is empty.

**Note for the next step:**

Two commits on `master`, following the run's convention (`r_f0d47e59d627: ` subject, prose body, `Co-Authored-By` trailer):
- `ad319e5` `r_f0d47e59d627: README documenting how to run the server, the tests and the checks` — exactly the one staged file, +211/-0.
- `63b4625` `r_f0d47e59d627: devlog note for i_8390774b5dc3` — the DEVLOG entry in its own commit.

The code commit's body records the decisions the file itself doesn't explain: why the commands are written as `python` with a `python3` substitution note, why the 3.10 floor is stated for the repo rather than for the app, why the default data path follows the code over `ASSUMPTIONS.md`, and why no dependency-manifest stub was added.

Post-commit re-verify from a `git archive HEAD` copy, all green: item verify `README OK`, exit 0; negative control fails as required. Siblings and the closeout item's commands all pass against the committed tree: `compileall OK`, `Ran 32 tests ... OK` (~8.4s), `ALL CHECK SCRIPTS OK` (`e2e 37`, `persistence 30`, `filter 52`, `robustness 169`, `escaping 264`), `stdlib_check: 14 files scanned, 0 violations`, `NO DEP FILES`. Archive copy and temp data dirs removed; no `/tmp/todo-*` leftovers, no stray `todo.json`, no orphaned servers (the one `pgrep` hit was the check command's own shell matching its argument string).

Item i_8390774b5dc3 can move to satisfied. **Remaining checklist work:** only the closeout item i_d6249ba9c406, whose three verify commands were all just run green against the committed tree, so it should need no fixes.

Two things the closeout step should know. The store/HTTP test split is **16/16**, not the 13/19 the i_fb7984fd4931 devlog entry recorded; the 32 total is right and nothing depends on the split, but don't quote the old figure. And `ASSUMPTIONS.md` still says the default data path is `./todo_data.json` while the code and the README say `./todo.json`; `.gitignore` covers both names so nothing leaks, but a reader trusting ASSUMPTIONS.md looks for the wrong file. That mismatch is recorded in the DEVLOG as an open follow-up and is outside every current item's scope, so it needs either a new item or an explicit decision to leave it.


## 2026-07-30 — i_d6249ba9c406 — Close out the run: make every acceptance check green together — all Python sources compile, the stdlib-only scan is clean, the unittest suite passes, and all five `scripts/*_check.py` checks pass in sequence against the built app — fixing any failures found.

COMMIT complete. No source changes were needed: every acceptance check was already green together, so this entry is the only artefact of the item.

**Result, run against a `git archive HEAD` copy at `607b000` (not the working tree):**

- `python -m compileall -q todo tests scripts` → `compileall OK`; 14 Python files.
- `scripts/*_check.py` in sequence → `e2e checks: 37`, `persistence checks: 30`, `filter checks: 52`, `robustness checks: 169`, `escaping checks: 264`, then `ALL CHECK SCRIPTS OK`; 552 assertions total.
- `scripts/stdlib_check.py .` → `stdlib_check: 14 files scanned, 0 violations`; none of `requirements.txt`, `pyproject.toml`, `setup.py`, `setup.cfg`, `Pipfile` exist → `STDLIB ONLY OK`.
- `python -m unittest discover -s tests -t .` → `Ran 32 tests ... OK`, ~8.9s (16 store, 16 HTTP).

**Stability, since every one of these binds real sockets:** the full check-script sequence plus the unittest suite was run three consecutive times in the working tree, green every round, before the archive run. The HTTP tests and the check scripts each take an ephemeral port and a fresh temp data file, so repeated and back-to-back runs do not collide. Verification writes nothing into the repo beyond gitignored `__pycache__/`, leaves no `/tmp/todo-*` directories and no stray `todo.json`, and orphans no server processes.

**A trap for anyone re-running the second command:** the `|| exit 1` inside the loop is what makes a failing check script abort the sequence, and piping the loop through `tail`, `head` or similar discards that exit status, so a broken check would still print a green-looking tail. Run it unpiped.

**Still open at close of run, deliberately unfixed:** `ASSUMPTIONS.md` gives the default data file as `./todo_data.json`, while `server.DEFAULT_DATA_FILE`, the README and every verify command use `./todo.json`. Nothing depends on the stale value and `.gitignore` covers both names, so nothing leaks and no check fails, but a reader who trusts `ASSUMPTIONS.md` will look for a file that is never written. Fixing it was outside the scope of this item and of every other item in the checklist; it wants either a new item or an explicit decision to leave the document as a historical record. Also note that the i_fb7984fd4931 entry above records the store/HTTP test split as 13/19; the real split is 16/16 and the 32 total is correct.
## 2026-07-30 — i_d6249ba9c406 — Close out the run: make every acceptance check green together — all Python sources compile, the stdlib-only scan is clean, the unittest suite passes, and all five `scripts/*_check.py` checks pass in sequence against the built app — fixing any failures found.

COMMIT complete. Item i_d6249ba9c406 is committed, re-verified from the committed tree, and `git status` is empty.

**Note for the next step:**

One commit on `master`: `c9b6cfa` `r_f0d47e59d627: devlog note for i_d6249ba9c406`, DEVLOG.md only, +17/-0. No source commit exists for this item because no source change was needed: all three verify commands were already green together on `607b000`. The commit body records why the item produced only a devlog entry.

Verification was run against a `git archive HEAD` copy of `607b000`, not the working tree, so the numbers reflect the committed state: `compileall OK`; `ALL CHECK SCRIPTS OK` with e2e 37, persistence 30, filter 52, robustness 169, escaping 264 (552 assertions); `stdlib_check: 14 files scanned, 0 violations` plus no dependency manifest → `STDLIB ONLY OK`; `Ran 32 tests ... OK` (~8.9s, 16 store / 16 HTTP). Re-run after the commit in the working tree, all three still green. Archive copy removed; no `/tmp/todo-*` leftovers, no stray `todo.json`, only gitignored `__pycache__/` written.

Item i_d6249ba9c406 can move to satisfied, and with it the checklist is complete: server, store, CRUD, filters, restart persistence, stdlib-only enforcement, 32-test suite, five acceptance checks and the README are all in place and verified together.

Two things to carry out of the run. Do not pipe the check-script loop through `tail` or `head`, since that discards the exit status the loop's `|| exit 1` depends on and a broken check would still look green. And `ASSUMPTIONS.md` still names `./todo_data.json` as the default data file while the code, README and every verify command use `./todo.json`; nothing depends on the stale value and `.gitignore` covers both names, so no check fails, but it is the one known documentation defect left open and needs either a new item or an explicit decision to leave it.

