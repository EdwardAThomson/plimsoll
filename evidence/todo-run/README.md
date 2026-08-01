# To-do

A single-user to-do list web app served over HTTP, built with nothing but the
Python standard library. Add tasks, mark them done or active again, edit their
text, delete them, and filter the list by status. Tasks are stored in a JSON
file on disk, so they survive a server restart.

The UI is server-rendered HTML forms with POST/Redirect/GET, so it works in any
browser with JavaScript disabled.

## Requirements

Python 3.10 or newer, and nothing else. There is no `pip install` step, no
virtualenv to create, and no `requirements.txt` / `pyproject.toml` on purpose:
every import in `todo/`, `tests/` and `scripts/` resolves from the standard
library. `scripts/stdlib_check.py` enforces that (see
[Acceptance checks](#acceptance-checks)).

The app package itself works on older Python 3 releases; 3.10 is the floor for
the repo as a whole, because `scripts/stdlib_check.py` uses
`sys.stdlib_module_names`, which arrived in 3.10.

Every command below is written as `python`. On systems where only `python3` is
on the PATH (most Linux distributions), use `python3` instead; the arguments are
identical.

## Run the server

From the repo root:

```sh
python -m todo
```

That listens on <http://127.0.0.1:8000/> and keeps tasks in `./todo.json`. To
pick a port:

```sh
python -m todo --port 8080
```

The startup line names the address and the data file actually in use:

```
todo: serving http://127.0.0.1:8080/ (data: /home/you/todo-run/todo.json)
```

Open that URL in a browser. Ctrl-C stops the server. If the port is already
taken, the server prints `todo: cannot bind ...` and exits with status 2.

### Options

```
python -m todo [--port PORT] [--host HOST] [--data PATH] [--verbose]
```

| Option | Default | Notes |
| --- | --- | --- |
| `--port PORT` | `8000` | `--port 0` picks a free port; the startup line reports the one it got. |
| `--host HOST` | `127.0.0.1` | Loopback only by default. Pass `0.0.0.0` to reach it from another machine (there is no authentication, so only do that on a network you trust). |
| `--data PATH` | `./todo.json` | The JSON file tasks are kept in. Parent directories are created as needed. |
| `--verbose` | off | Log every request to stderr. Also enabled by a non-empty `TODO_VERBOSE`. |

### Choosing the data file

The path is resolved in this order, first one set wins:

1. `--data PATH`
2. `$TODO_DB`
3. `$TODO_DATA`
4. `./todo.json`, relative to the current directory

An empty value counts as unset, so `TODO_DB=` falls through to the next source
rather than naming a file called `''`. Two ways to keep a list somewhere other
than the working directory:

```sh
python -m todo --data ~/.local/share/todo.json
TODO_DB=~/.local/share/todo.json python -m todo
```

## Using it

The page has an add box, filter links across the top with a count each, and one
row per task carrying a toggle button, an inline edit field and a delete button.

- **Add** a task by typing in the box and submitting. Blank submissions are
  ignored rather than creating an unnamed task.
- **Toggle** with the checkbox button on the left of a row: `☐` marks it done,
  `✓` marks it active again.
- **Edit** by changing the text in the row's field and pressing Save. An empty
  edit is ignored, so a task cannot be blanked out by accident.
- **Delete** removes the task immediately; there is no undo.
- **Filter** with the All / Active / Done links. The current filter travels
  through every action, so you stay in the view you were looking at, and the
  filtered views are ordinary URLs you can bookmark.

Endpoints, if you want to drive it with `curl` instead of a browser:

| Route | Fields | Result |
| --- | --- | --- |
| `GET /` | `?status=all\|active\|done` | The list page. `?filter=` is accepted as an alias. An unrecognised value falls back to `all`. |
| `POST /add` | `text` | Appends a task. |
| `POST /toggle` | `id`, `done` (`1`/`0`, omit to flip) | Sets or flips the done state. |
| `POST /edit` | `id`, `text` | Replaces the task's text. |
| `POST /delete` | `id` | Removes the task. |

Every `POST` answers `303 See Other` back to the list and also accepts a
`status` field, echoed into the redirect target. Unknown paths are `404`;
missing, blank or unparseable fields end in a `4xx` or a redirect that changes
nothing, never a `500`.

## Data file and persistence

The data file is a JSON list of task objects:

```json
[
  {
    "id": 1,
    "text": "buy milk",
    "done": false,
    "created_at": "2026-07-30T12:10:16.123456+00:00"
  }
]
```

Every change rewrites the whole file atomically (a temp file in the same
directory, then `os.replace`), so an interrupted write cannot leave a
half-written list behind. A missing, empty or corrupt file loads as an empty
list rather than raising, which means a first run and a damaged file both start
clean instead of failing to boot. Individual records that cannot be read (no
usable `id`, empty text) are skipped rather than repaired.

Task ids come from a high-water counter, so deleting a task does not free its id
for the next one within a running server.

## Tests

The suite is stdlib `unittest`, with no third-party test framework:

```sh
python -m unittest discover -s tests -t .
```

32 tests, roughly 9 seconds. `tests/test_store.py` covers the storage layer
(add, filter by status, toggle, edit, delete, persistence across a fresh store
on the same file, missing and corrupt files); `tests/test_http.py` exercises the
request handler over a real loopback server on an ephemeral port, including
persistence across a restarted server, unknown paths, empty submissions and HTML
escaping.

Add `-v` for per-test output, or name one case:

```sh
python -m unittest discover -s tests -t . -v
python -m unittest tests.test_store -v
```

## Acceptance checks

The scripts in `scripts/` are end-to-end checks rather than unit tests: each one
spawns a real `python -m todo` process on an ephemeral port against a temporary
data file, drives it over HTTP the way a browser without JavaScript would, and
asserts on the served HTML.

```sh
python scripts/e2e_check.py           # the whole task lifecycle
python scripts/persistence_check.py   # state survives a full restart
python scripts/filter_check.py        # all/active/done partition the list
python scripts/robustness_check.py    # malformed input is refused, not crashed on
python scripts/escaping_check.py      # task text is escaped everywhere it renders
```

Each prints its tally (`e2e checks: 37`) and exits non-zero on the first failed
assertion. All five in sequence:

```sh
for s in e2e persistence filter robustness escaping; do
    python scripts/${s}_check.py || break
done
```

Setting `TODO_CHECK_INVERT=1` flips every assertion, so a check script can be
made to fail on demand. That is how the checks are shown to be wired up at all
rather than passing vacuously:

```sh
TODO_CHECK_INVERT=1 python scripts/e2e_check.py   # must fail
```

The dependency gate is separate. It ast-parses every `*.py` file under a root
(default `.`) and flags any import that is neither standard library nor local:

```sh
python scripts/stdlib_check.py .
# stdlib_check: 14 files scanned, 0 violations
```

## Layout

```
todo/__main__.py   entry point for `python -m todo`
todo/server.py     HTTP server, routing, HTML rendering, CLI
todo/store.py      TaskStore: the JSON-file persistence layer
tests/             stdlib unittest suite (store + HTTP)
scripts/           acceptance checks and the stdlib-only gate
SPEC.md            goal and acceptance criteria
ASSUMPTIONS.md     decisions taken where the goal was underspecified
DEVLOG.md          per-item build notes
```
