---
harness:
  generated_by: build-harness/0.1
  run_id: r_abe87faeb35f
  generated_at: 2026-07-30T11:39:16Z
  regenerable: true
---

## Goal

Build a single-user to-do list web app, served over HTTP so it works in an ordinary browser, using only the Python standard library (no pip installs). The app must let one user add tasks, mark them done (and undone), edit task text, delete tasks, and filter the visible list by status (all / active / done). Tasks must persist across server restarts via on-disk storage. The deliverable includes an automated test suite covering the storage layer and the HTTP request handlers, plus documentation (README) describing how to run the server and the tests.

## Mode

closed — The end state is fully writable in advance: a fixed feature set (add, toggle done, edit, delete, filter by status), a fixed transport (HTTP via stdlib http.server), a fixed persistence requirement (survives restart), and a test suite. Every requirement maps to a concrete, checkable artifact, so there is no open-ended exploration.

## Acceptance

- The repository has a runnable entry point that starts an HTTP server using only the Python standard library, and it imports cleanly. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python -c "import importlib,sys; sys.path.insert(0,'.'); m=importlib.import_module('todo.server'); assert hasattr(m,'main') or hasattr(m,'run'), 'no main/run entry point'; print('server module OK')"`
- No third-party dependencies: the project declares no pip requirements and every import in the source resolves against a bare standard-library interpreter. — `cd /home/edward/Projects/scratch/todo-run && test ! -f requirements.txt && /home/edward/Projects/build-harness/.venv/bin/python -S -c "import sys; sys.path.insert(0,'.'); import todo.server, todo.storage, todo.app; print('stdlib-only imports OK')"`
- The full test suite passes. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python -m unittest discover -s tests -t . -v`
- The test suite is non-trivial: at least 12 test cases are collected across at least 2 test modules. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python -c "import unittest; s=unittest.defaultTestLoader.discover('tests', top_level_dir='.'); n=s.countTestCases(); import glob; m=len(glob.glob('tests/test_*.py')); print('tests',n,'modules',m); assert n>=12 and m>=2, (n,m)"`
- A running server returns an HTML page at GET / with HTTP 200 and a text/html content type. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python scripts/smoke.py`
- End-to-end HTTP lifecycle against a live server: add a task, edit its text, mark it done, filter by status, then delete it — each step observable in the served HTML. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python scripts/smoke.py --full`
- Tasks persist across a server restart: a task added to a fresh data file is still present after the server process is stopped and started again with the same data file. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python scripts/smoke.py --restart`
- Status filtering is correct at the data layer: 'all' returns every task, 'active' only undone tasks, 'done' only completed tasks. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python -m unittest discover -s tests -t . -k filter -v`
- Malformed or hostile input is rejected rather than crashing the server: empty task text, unknown task id, and an unknown path each produce a defined HTTP status (4xx or redirect) and no traceback. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python -m unittest discover -s tests -t . -k error -v`
- Task text is HTML-escaped when rendered, so a task containing markup is not interpreted as HTML. — `cd /home/edward/Projects/scratch/todo-run && /home/edward/Projects/build-harness/.venv/bin/python -m unittest discover -s tests -t . -k escap -v`
- README.md exists and documents how to start the server (including host/port and data-file location) and how to run the tests, with the documented commands matching the actual entry points. — `cd /home/edward/Projects/scratch/todo-run && test -f README.md && grep -qi 'unittest' README.md && grep -qiE 'python .*(todo|server)' README.md && grep -qiE 'localhost|127\.0\.0\.1|:8000' README.md && echo 'README OK'`
- The working tree is a git repository with the work committed and no uncommitted changes to tracked files. — `cd /home/edward/Projects/scratch/todo-run && /usr/bin/git rev-parse --git-dir >/dev/null && /usr/bin/git diff --quiet && /usr/bin/git diff --cached --quiet && test -n "$(/usr/bin/git log --oneline -1)" && echo 'clean committed tree'`
- The runtime data file is not committed to git (it is generated, and ignored). — `cd /home/edward/Projects/scratch/todo-run && test -f .gitignore && grep -qE 'tasks\.json|\*\.json|data/' .gitignore && test -z "$(/usr/bin/git ls-files | grep -E '^(data/)?tasks\.json$')" && echo 'data file not tracked'`

## Scope

- Python-stdlib-only HTTP server built on http.server.ThreadingHTTPServer with a single request handler; no external web framework and no pip installs.
- Package layout under todo/: storage.py (JSON-file task store with atomic writes and integer ids), app.py (routing, HTML rendering, form parsing, HTML escaping), server.py (CLI entry point with --host, --port, --data-file arguments).
- Task model: id (int), text (str, non-empty after strip), done (bool), created_at (ISO-8601 string).
- Full CRUD over HTML forms with POST + 303 redirect (post/redirect/get): create task, toggle done/undone, edit text (inline edit form), delete task.
- Status filtering via query string ?filter=all|active|done, with the active filter preserved across mutations by round-tripping it in redirect targets.
- Persistence to a JSON file on disk (default data/tasks.json), loaded on startup and rewritten atomically (temp file + os.replace) on every mutation, so state survives a restart.
- Server-side HTML escaping of all user-supplied task text via html.escape.
- Inline CSS served from the handler (no external assets, no CDN) so the page is styled without network access.
- Test suite under tests/ using unittest: test_storage.py (persistence round-trip, reload from disk, id assignment, filtering, edit/delete semantics, empty-text rejection) and test_app.py (HTTP handler tests driven against a real ThreadingHTTPServer on an ephemeral port using urllib.request — status codes, redirects, rendered content, escaping, unknown id, unknown path).
- scripts/smoke.py: a stdlib script that boots the server on an ephemeral port in a temp data directory and asserts the end-to-end lifecycle; supports --full and --restart modes used by the acceptance commands.
- README.md documenting the design, how to run the server, the CLI flags, the data-file location, and how to run the tests.
- .gitignore excluding the runtime data file and __pycache__, plus a git commit of the finished work.

## Out of scope

- User accounts, login, sessions, or any authentication/authorization — the prompt specifies a single user.
- Multi-user concurrency semantics beyond a process-level lock guarding file writes.
- A database (SQLite, Postgres) or an ORM; persistence is a plain JSON file.
- Any pip-installable dependency, including Flask/FastAPI, pytest, requests, Playwright, and Selenium.
- A JavaScript single-page frontend, build tooling, bundlers, or a client-side framework; the UI is server-rendered HTML forms.
- A JSON/REST API intended for external consumers, API versioning, or OpenAPI docs.
- Deployment artifacts: Dockerfile, systemd units, reverse-proxy config, TLS/HTTPS termination, or cloud provisioning.
- Task features not named in the prompt: due dates, priorities, tags, subtasks, recurring tasks, reminders, search, drag-and-drop reordering, or bulk actions.
- Internationalization, accessibility auditing beyond basic semantic HTML and labels, and mobile-native apps.
- Data migration tooling or schema versioning for the JSON file.
- Automated visual/browser-rendering verification (see the acknowledged gap in acceptance).

## Environment

- OS is Linux 7.0.2-2-pve; os.replace-based atomic file writes and ephemeral-port binding both work as expected. — probe: `uname -sr`
- The only usable Python interpreter is /home/edward/Projects/build-harness/.venv/bin/python; bare `python` is NOT on PATH, so every command must name the interpreter by absolute path. — probe: `command -v python3; command -v python || echo 'python ABSENT'`
- The interpreter's standard library provides http.server, urllib.request, json, html, argparse, threading, tempfile, and unittest — everything the build needs, so no pip install is required. — probe: `/home/edward/Projects/build-harness/.venv/bin/python -c "import http.server, urllib.request, json, html, argparse, threading, tempfile, unittest, os; print('stdlib complete')"`
- pytest is not needed and must not be assumed; test discovery uses the stdlib unittest runner. — probe: `/home/edward/Projects/build-harness/.venv/bin/python -m unittest --help >/dev/null && echo 'unittest runner available'`
- git 2.43.0 is available at /usr/bin/git and the target directory is already a git repository on branch master with a clean tree. — probe: `/usr/bin/git --version && cd /home/edward/Projects/scratch/todo-run && /usr/bin/git rev-parse --abbrev-ref HEAD`
- node v24.15.0 and npm 11.14.1 are present but deliberately unused — the prompt forbids anything outside the Python stdlib, so no JS toolchain enters the build. — probe: `command -v node; command -v npm`
- cargo and go are ABSENT; nothing in the plan depends on them. — probe: `command -v cargo || echo 'cargo ABSENT'; command -v go || echo 'go ABSENT'`
- docker 29.1.3 and GNU Make 4.3 are available but intentionally unused; acceptance commands invoke the interpreter directly so they do not depend on a daemon or a Makefile. — probe: `command -v docker; command -v make`
- No headless browser or browser-automation library is available (no Playwright, Selenium, or chromedriver), and installing one would violate the no-pip constraint — hence browser-visual verification is an acknowledged gap. — probe: `/home/edward/Projects/build-harness/.venv/bin/python -c "import importlib.util as u; print('playwright' , u.find_spec('playwright')); print('selenium', u.find_spec('selenium'))"; command -v chromedriver || echo 'chromedriver ABSENT'`
- Binding to an ephemeral port on 127.0.0.1 succeeds, so tests and smoke checks can run a real server without colliding with port 8000. — probe: `/home/edward/Projects/build-harness/.venv/bin/python -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print('bound', s.getsockname()); s.close()"`
