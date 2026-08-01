---
harness:
  generated_by: build-harness/0.1
  run_id: r_f0d47e59d627
  generated_at: 2026-07-30T12:10:16Z
  regenerable: true
---

## Goal

Build a single-user to-do list web app served over HTTP, implemented using only the Python standard library (no pip installs). A user can add tasks, mark them done/undone, edit task text, delete tasks, and filter the list by status (all/active/done). Tasks persist across server restarts via on-disk storage. The app is usable in a browser at a served HTTP endpoint, and ships with an automated test suite (stdlib unittest) covering the storage layer and the HTTP endpoints, plus documentation (README) describing how to run the server and the tests.

## Mode

closed — The operator prompt enumerates a fixed, finite feature set (add, mark done, edit, delete, filter, persist, serve over HTTP, tests). The finished end state can be written down in advance and each capability checked by a runnable command, so the run terminates on a fixed acceptance list rather than on open-ended exploration.

## Acceptance

- The repository has no pip/third-party dependencies: no requirements.txt/pyproject/setup.py declaring installs, and every module imported by the app resolves from the Python standard library. — `cd /home/edward/Projects/scratch/todo-run && ! ls requirements.txt pyproject.toml setup.py setup.cfg Pipfile 2>/dev/null | grep -q . && /home/edward/Projects/build-harness/.venv/bin/python -c "import sys,pathlib,ast; stdlib=set(sys.stdlib_module_names); bad=[]
for p in pathlib.Path('.').rglob('*.py'):
    if any(part in {'.git','.venv','node_modules'} for part in p.parts): continue
    tree=ast.parse(p.read_text())
    local={q.stem for q in pathlib.Path('.').rglob('*.py')} | {d.name for d in pathlib.Path('.').rglob('*') if d.is_dir()}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                root=a.name.split('.')[0]
                if root not in stdlib and root not in local: bad.append((str(p), a.name))
        elif isinstance(n, ast.ImportFrom) and n.level==0 and n.module:
            root=n.module.split('.')[0]
            if root not in stdlib and root not in local: bad.append((str(p), n.module))
print('NON-STDLIB IMPORTS:', bad); sys.exit(1 if bad else 0)"`
- The full test suite passes using the stdlib unittest runner with no third-party test framework. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python -m unittest discover -s tests -t . -v`
- The test suite is non-trivial: it runs at least 8 tests and covers the storage layer and the HTTP request handling (add, toggle done, edit, delete, filter, persistence). — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python -m unittest discover -s tests -t . 2>&1 | tee /tmp/todo_tests.out && /home/edward/Projects/build-harness/.venv/bin/python -c "import re,sys; t=open('/tmp/todo_tests.out').read(); m=re.search(r'Ran (\d+) test', t); n=int(m.group(1)) if m else 0; print('tests run:', n); sys.exit(0 if n>=8 else 1)"`
- The server starts from a documented entrypoint on a configurable port and serves an HTML page containing the to-do UI at GET / with HTTP 200 and an HTML content type. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python -c "
import subprocess,sys,time,urllib.request,os,signal,tempfile
d=tempfile.mkdtemp(); env=dict(os.environ, TODO_DB=os.path.join(d,'todo.json'), TODO_DATA=os.path.join(d,'todo.json'))
p=subprocess.Popen([sys.executable,'-m','todo','--port','8731'],env=env)
try:
    for _ in range(50):
        try:
            r=urllib.request.urlopen('http://127.0.0.1:8731/'); break
        except Exception: time.sleep(0.2)
    else: raise SystemExit('server did not start')
    body=r.read().decode(); assert r.status==200, r.status
    assert 'html' in r.headers.get('Content-Type','').lower(), r.headers.get('Content-Type')
    assert '<form' in body.lower(), 'no form in page'
    print('OK: GET / serves HTML UI')
finally:
    p.terminate(); p.wait(timeout=10)
"`
- End-to-end over real HTTP: a task can be added, edited, marked done, and deleted, and the list reflects each change. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python scripts/e2e_check.py`
- Tasks persist across a full server restart: a task added before shutdown is still present, with its done state, after the server is started again against the same data file. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python scripts/persistence_check.py`
- Filtering by status works over HTTP: the all/active/done views each return only the matching tasks. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python scripts/filter_check.py`
- A README.md exists at the repo root documenting how to run the server (including port/data-file configuration) and how to run the tests, and the documented commands are the ones that actually work. — `cd /home/edward/Projects/scratch/todo-run && test -f README.md && grep -qi 'unittest' README.md && grep -qi 'port' README.md && grep -qiE 'python -m todo|python todo' README.md && echo 'README OK'`
- All Python sources compile cleanly under the target interpreter (no syntax errors anywhere in the tree). — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python -m compileall -q todo tests scripts && echo 'compileall OK'`
- Malformed or hostile input is handled without a 500: unknown paths return 404, and a POST with missing/empty fields returns a 4xx or redirects rather than crashing the handler. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python scripts/robustness_check.py`
- Task text is escaped when rendered, so HTML/script content in a task title cannot break out of the page markup. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python scripts/escaping_check.py`
- The app works in a real browser with JavaScript disabled or enabled — the core flows are plain HTML form POSTs with redirects, not JS-only. (Confirmed structurally by the e2e checks, which drive the app with urllib and no JS engine; genuine visual/browser rendering is an acknowledged gap — no browser automation tooling is available in this environment.) — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python scripts/e2e_check.py && echo 'no-JS flows OK'`

## Scope

- A `todo` Python package runnable as `python -m todo` that starts an http.server-based HTTP server on a configurable port (CLI flag `--port`, default 8000) and data file (CLI flag `--data` / env `TODO_DB`, default ./todo_data.json).
- Storage layer: JSON file persistence with atomic writes (write temp + os.replace), stable integer task ids, and fields id/text/done/created_at. Loads existing file on start; tolerates a missing file by starting empty.
- HTTP endpoints for the full CRUD surface: GET / (list, with ?filter=all|active|done), POST /add, POST /edit, POST /toggle, POST /delete — each POST performing a 303 redirect back to the list preserving the active filter (POST/Redirect/GET).
- Server-rendered HTML UI (single page, inline CSS, no external assets, no CDN) with an add form, per-task edit form, done checkbox/toggle button, delete button, and all/active/done filter links.
- HTML escaping of all user-supplied text on render.
- Test suite under tests/ using stdlib unittest: unit tests for the storage layer (add/edit/toggle/delete/filter/round-trip persistence) and integration tests that start the handler against a temp data file and exercise every endpoint over real HTTP.
- Helper check scripts under scripts/ (e2e, persistence, filter, robustness, escaping) that the acceptance commands invoke, each using only the standard library.
- README.md documenting purpose, how to run the server, port/data-file configuration, the endpoint list, and how to run the tests.

## Out of scope

- User accounts, authentication, sessions, or multi-user support — the prompt says one user.
- Any third-party dependency, pip install, virtualenv setup, or JS/CSS framework fetched from a CDN.
- A database server (SQLite via the stdlib `sqlite3` module would be permissible but JSON was chosen; no Postgres/MySQL/Redis).
- Deployment, Docker packaging, systemd units, TLS/HTTPS, or reverse-proxy configuration.
- Due dates, priorities, tags, categories, sub-tasks, search, sorting controls, reminders, or recurring tasks.
- A REST/JSON API intended for external clients, a separate SPA frontend, or WebSocket live updates.
- Browser-automation or visual-regression testing (no such tooling is present in this environment).
- Concurrency hardening beyond a single-user local server (no multi-process file locking, no horizontal scaling).

## Environment

- OS is Linux 7.0.2-2-pve. — probe: `uname -sr`
- The Python interpreter for all verify commands is /home/edward/Projects/build-harness/.venv/bin/python; bare `python` is NOT on PATH, so it must never be used unqualified in a verify command. — probe: `command -v python3; command -v python || echo 'python ABSENT'`
- The interpreter's version supports sys.stdlib_module_names (Python 3.10+), which the dependency-audit acceptance command relies on. — probe: `/home/edward/Projects/build-harness/.venv/bin/python -c "import sys; print(sys.version); print(len(sys.stdlib_module_names))"`
- git 2.43.0 is available at /usr/bin/git and the target directory is a git repository on branch master. — probe: `command -v git && git -C /home/edward/Projects/scratch/todo-run rev-parse --abbrev-ref HEAD`
- node v24.15.0 and npm 11.14.1 are present but deliberately unused — the prompt restricts the implementation to the Python standard library. — probe: `command -v node; command -v npm`
- cargo and go are ABSENT; nothing in this run depends on them. — probe: `command -v cargo || echo 'cargo ABSENT'; command -v go || echo 'go ABSENT'`
- docker 29.1.3 and GNU Make 4.3 are present but unused — no containerisation or Makefile is in scope. — probe: `command -v docker; command -v make`
- No browser-automation tooling (playwright, selenium, chromedriver) is available, and pip installs are forbidden, so browser rendering cannot be machine-verified. — probe: `command -v chromedriver || command -v playwright || echo 'browser automation ABSENT'`
- Local TCP ports on 127.0.0.1 can be bound by test/verify processes; acceptance scripts use fixed high ports (8731+) or ephemeral port 0 and always terminate the server they start. — probe: `/home/edward/Projects/build-harness/.venv/bin/python -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print('bound', s.getsockname()); s.close()"`
- The target directory /home/edward/Projects/scratch/todo-run currently has no existing documentation, so README.md is created fresh by this run. — probe: `ls /home/edward/Projects/scratch/todo-run`
