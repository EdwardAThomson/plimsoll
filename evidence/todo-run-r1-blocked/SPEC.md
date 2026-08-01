---
harness:
  generated_by: build-harness/0.1
  run_id: r_2bafbad92ca9
  generated_at: 2026-07-30T01:33:03Z
  regenerable: true
---

## Goal

Build a single-user to-do list web application in Python using only the standard library (no pip installs), served over HTTP so it is usable in a browser. The app must let the user add tasks, mark them done (and undone), edit task text, delete tasks, and filter the list by status (all / active / done). Tasks must persist across server restarts via on-disk storage. The deliverable includes the server, a browser-usable HTML/CSS/JS front end served by that same server, a persistence layer, an automated test suite runnable with the standard library unittest runner, and documentation (README) describing how to run the app and the tests.

## Mode

closed — The end state is fully writable in advance: a fixed feature list (add, mark done, edit, delete, filter by status), a fixed persistence requirement (survives restart), a fixed technology constraint (Python stdlib only, HTTP server), and tests. Every requirement maps to a runnable check, so completion is decidable rather than open-ended exploration.

## Acceptance

- The repository root contains the app package/module, an entry point `app.py` that starts the HTTP server, and a `tests/` directory. — `test -f app.py && test -d todoapp && test -d tests && echo OK`
- All Python sources compile under the run environment's interpreter (syntax/import sanity). — `/home/edward/Projects/build-harness/.venv/bin/python -m compileall -q app.py todoapp tests && echo OK`
- No third-party imports are used anywhere: every top-level import in the project resolves within the Python standard library, and no requirements.txt / pyproject dependency list is required to run. — `/home/edward/Projects/build-harness/.venv/bin/python -c "import ast,pathlib,sys; std=set(sys.stdlib_module_names); bad=[]; [bad.append((str(p),n)) for p in pathlib.Path('.').rglob('*.py') if '.venv' not in str(p) for node in ast.walk(ast.parse(p.read_text())) for n in ([a.name.split('.')[0] for a in node.names] if isinstance(node,ast.Import) else ([ (node.module or '').split('.')[0] ] if isinstance(node,ast.ImportFrom) and node.level==0 else [])) if n and n not in std and n not in {'todoapp','app','tests'}]; print('BAD',bad) if bad else print('OK')"`
- The full test suite passes via the standard-library unittest runner with zero failures and zero errors. — `/home/edward/Projects/build-harness/.venv/bin/python -m unittest discover -s tests -t . -v`
- The test suite contains real coverage of each required behaviour: add, toggle done, edit, delete, filter, and persistence-across-restart are each exercised by at least one named test. — `/home/edward/Projects/build-harness/.venv/bin/python -c "import re,pathlib; src=''.join(p.read_text() for p in pathlib.Path('tests').rglob('*.py')); names=set(re.findall(r'def (test_\w+)', src)); need=['add','done','edit','delete','filter','persist']; missing=[k for k in need if not any(k in n for n in names)]; print('MISSING',missing) if missing else print('OK', len(names), 'tests')"`
- Starting `app.py` binds an HTTP port and serves an HTML page at GET / with HTTP 200 and Content-Type text/html. — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import subprocess,sys,time,urllib.request,os,signal,tempfile
d=tempfile.mkdtemp(); env=dict(os.environ, TODO_DB=os.path.join(d,'t.json'), PORT='8731')
p=subprocess.Popen([sys.executable,'app.py'],env=env)
try:
    for _ in range(50):
        try:
            r=urllib.request.urlopen('http://127.0.0.1:8731/',timeout=1)
            assert r.status==200, r.status
            ct=r.headers.get('Content-Type','')
            assert 'text/html' in ct, ct
            body=r.read().decode()
            assert '<' in body and 'html' in body.lower()
            print('OK',r.status,ct); break
        except AssertionError: raise
        except Exception: time.sleep(0.2)
    else: raise SystemExit('server never answered on 127.0.0.1:8731')
finally:
    p.terminate(); p.wait(timeout=10)
PY`
- End-to-end over real HTTP against a running server: a task can be created, listed, edited, toggled done, filtered by status (all/active/done returning the correct subsets), and deleted. — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import subprocess,sys,time,json,os,urllib.request,tempfile
B='http://127.0.0.1:8732'
def req(m,path,data=None):
    body=json.dumps(data).encode() if data is not None else None
    r=urllib.request.Request(B+path,data=body,method=m,headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(r,timeout=5) as resp:
        raw=resp.read().decode()
        return resp.status,(json.loads(raw) if raw.strip() else None)
d=tempfile.mkdtemp(); env=dict(os.environ,TODO_DB=os.path.join(d,'t.json'),PORT='8732')
p=subprocess.Popen([sys.executable,'app.py'],env=env)
try:
    for _ in range(50):
        try: urllib.request.urlopen(B+'/api/tasks',timeout=1); break
        except Exception: time.sleep(0.2)
    else: raise SystemExit('server never came up')
    s,a=req('POST','/api/tasks',{'title':'alpha'}); assert s in (200,201),s
    s,b=req('POST','/api/tasks',{'title':'beta'}); assert s in (200,201),s
    s,lst=req('GET','/api/tasks'); assert s==200 and len(lst)==2,(s,lst)
    ida=a['id']; idb=b['id']
    s,_=req('PUT','/api/tasks/%s'%ida,{'title':'alpha-edited'}); assert s==200,s
    s,_=req('PUT','/api/tasks/%s'%idb,{'done':True}); assert s==200,s
    s,lst=req('GET','/api/tasks'); titles={t['title']:t['done'] for t in lst}
    assert titles.get('alpha-edited') is False, titles
    assert titles.get('beta') is True, titles
    s,act=req('GET','/api/tasks?status=active'); assert s==200 and [t['title'] for t in act]==['alpha-edited'],(s,act)
    s,dn=req('GET','/api/tasks?status=done'); assert s==200 and [t['title'] for t in dn]==['beta'],(s,dn)
    s,al=req('GET','/api/tasks?status=all'); assert s==200 and len(al)==2,(s,al)
    s,_=req('DELETE','/api/tasks/%s'%ida); assert s in (200,204),s
    s,lst=req('GET','/api/tasks'); assert s==200 and len(lst)==1,(s,lst)
    print('OK end-to-end CRUD+filter')
finally:
    p.terminate(); p.wait(timeout=10)
PY`
- Tasks persist across a full server restart: data written by one server process is served by a freshly started process using the same store file. — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import subprocess,sys,time,json,os,urllib.request,tempfile
def up(port):
    for _ in range(50):
        try: urllib.request.urlopen('http://127.0.0.1:%d/api/tasks'%port,timeout=1); return True
        except Exception: time.sleep(0.2)
    return False
def post(port,title):
    r=urllib.request.Request('http://127.0.0.1:%d/api/tasks'%port,data=json.dumps({'title':title}).encode(),method='POST',headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(r,timeout=5) as resp: return json.loads(resp.read().decode())
d=tempfile.mkdtemp(); db=os.path.join(d,'t.json')
env=dict(os.environ,TODO_DB=db,PORT='8733')
p=subprocess.Popen([sys.executable,'app.py'],env=env)
try:
    assert up(8733),'first server never came up'
    post(8733,'survivor')
finally:
    p.terminate(); p.wait(timeout=10)
assert os.path.exists(db), 'store file not created at '+db
env2=dict(os.environ,TODO_DB=db,PORT='8734')
q=subprocess.Popen([sys.executable,'app.py'],env=env2)
try:
    assert up(8734),'second server never came up'
    with urllib.request.urlopen('http://127.0.0.1:8734/api/tasks',timeout=5) as resp:
        lst=json.loads(resp.read().decode())
    assert [t['title'] for t in lst]==['survivor'], lst
    print('OK persisted across restart')
finally:
    q.terminate(); q.wait(timeout=10)
PY`
- Invalid input is rejected rather than crashing the server: empty/whitespace-only title returns 4xx, and operations on an unknown task id return 404, with the server still healthy afterwards. — `/home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
import subprocess,sys,time,json,os,urllib.request,urllib.error,tempfile,http.client
B='http://127.0.0.1:8735'
def status(m,path,data=None):
    body=json.dumps(data).encode() if data is not None else None
    r=urllib.request.Request(B+path,data=body,method=m,headers={'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(r,timeout=5) as resp: return resp.status
    except urllib.error.HTTPError as e: return e.code
d=tempfile.mkdtemp(); env=dict(os.environ,TODO_DB=os.path.join(d,'t.json'),PORT='8735')
p=subprocess.Popen([sys.executable,'app.py'],env=env)
try:
    for _ in range(50):
        try: urllib.request.urlopen(B+'/api/tasks',timeout=1); break
        except Exception: time.sleep(0.2)
    else: raise SystemExit('server never came up')
    c=status('POST','/api/tasks',{'title':'   '}); assert 400<=c<500, 'empty title got %s'%c
    c=status('PUT','/api/tasks/does-not-exist',{'title':'x'}); assert c==404,'PUT unknown got %s'%c
    c=status('DELETE','/api/tasks/does-not-exist'); assert c==404,'DELETE unknown got %s'%c
    assert status('GET','/api/tasks')==200,'server unhealthy after bad requests'
    print('OK validation + 404s, server healthy')
finally:
    p.terminate(); p.wait(timeout=10)
PY`
- A README.md documents what the app is, how to start the server (exact command), the URL to open, how to run the tests, the TODO_DB/PORT environment overrides, and the stdlib-only constraint. — `/home/edward/Projects/build-harness/.venv/bin/python -c "import pathlib,re; t=pathlib.Path('README.md').read_text(); need=['app.py','unittest','TODO_DB','PORT','127.0.0.1']; missing=[k for k in need if k not in t]; assert len(t)>400, 'README too short: %d chars'%len(t); print('MISSING',missing) if missing else print('OK')"`
- The front end is served by the same Python server (no external CDN or network fetch required to render or operate the page). — `/home/edward/Projects/build-harness/.venv/bin/python -c "import pathlib,re; files=[p for p in pathlib.Path('.').rglob('*') if p.suffix in {'.html','.js','.css'} and '.venv' not in str(p)]; text=''.join(p.read_text() for p in files) + pathlib.Path('todoapp/server.py').read_text(); hits=re.findall(r'https?://(?!127\.0\.0\.1|localhost)[\w.-]+', text); print('EXTERNAL',sorted(set(hits))) if hits else print('OK', len(files), 'static files')"`
- The served HTML page wires up all five user actions client-side: it contains controls/handlers for add, toggle-done, edit, delete, and status filtering. — `/home/edward/Projects/build-harness/.venv/bin/python -c "import pathlib; text=''.join(p.read_text().lower() for p in pathlib.Path('.').rglob('*') if p.suffix in {'.html','.js'} and '.venv' not in str(p)); need=['add','edit','delete','filter','done']; missing=[k for k in need if k not in text]; print('MISSING',missing) if missing else print('OK')"`
- Git history exists and the working tree is clean at the end of the run (all work committed). — `/usr/bin/git rev-parse --verify HEAD >/dev/null && test -z "$(/usr/bin/git status --porcelain)" && echo OK`

## Scope

- A Python package `todoapp/` containing: a task model + store module with JSON-file persistence (atomic write via temp file + os.replace), and an `http.server`-based request handler exposing both the HTML UI and a JSON API.
- Entry point `app.py` that starts the server on 127.0.0.1, honouring `PORT` (default 8000) and `TODO_DB` (default `todo_data.json` in the working directory) environment variables.
- JSON API: `GET /api/tasks[?status=all|active|done]`, `POST /api/tasks` (create from {title}), `PUT /api/tasks/<id>` (edit title and/or set done), `DELETE /api/tasks/<id>`.
- Server-served front end: a single HTML page plus inline-or-served CSS and vanilla JavaScript that calls the JSON API — add form, per-task done checkbox, inline edit, delete button, and all/active/done filter controls.
- Input validation and error handling: reject empty/whitespace titles with 4xx, return 404 for unknown ids, return 400 for malformed JSON, and never let a bad request kill the process.
- Persistence that survives process restart, including tolerating a missing or empty store file on first start.
- A `tests/` suite using stdlib `unittest` covering the store layer (add/edit/toggle/delete/filter/persistence-reload) and the HTTP layer end-to-end against a server bound to an ephemeral port with a temp store file.
- `README.md` documenting purpose, run command, URL, test command, env var overrides, and the stdlib-only constraint.
- Git commits for the work, ending with a clean working tree.

## Out of scope

- Multi-user support, accounts, authentication, sessions, or authorization — the prompt specifies one user.
- Any third-party dependency, package install, virtualenv setup, or web framework (Flask/Django/FastAPI) — stdlib only.
- A real database engine beyond what the stdlib offers; no external DB server (no Postgres/MySQL/Redis), and no Docker packaging.
- Deployment, TLS/HTTPS, reverse proxy, systemd units, production WSGI/ASGI serving, or public-network exposure (binds loopback only).
- Due dates, priorities, tags, categories, subtasks, search, sorting UI, reminders, notifications, or recurring tasks — not requested.
- A build step, bundler, transpiler, TypeScript, or npm/node usage for the front end.
- Real-time sync, websockets, offline mode, or service workers.
- Browser-automation / headless-browser UI tests (no such tool is available in this environment); UI correctness is checked by static assertions plus HTTP-level end-to-end tests.
- Data import/export, migrations, or backup tooling.
- Accessibility and cross-browser certification beyond writing plain semantic HTML.

## Environment

- OS is Linux 7.0.2-2-pve; POSIX shell tooling (test, git) is available for acceptance commands. — probe: `uname -sr`
- The Python interpreter to use in every command is /home/edward/Projects/build-harness/.venv/bin/python; bare `python` is NOT on PATH, so it must never be invoked unqualified. — probe: `command -v python3; command -v python || echo 'python ABSENT'`
- The chosen interpreter's stdlib provides everything needed: http.server, json, uuid, threading, unittest, urllib.request, os.replace — no pip install is required at any point. — probe: `/home/edward/Projects/build-harness/.venv/bin/python -c "import http.server, json, uuid, threading, unittest, urllib.request, os; print('stdlib OK', __import__('sys').version)"`
- git 2.43.0 is at /usr/bin/git and the target directory is an existing clean git repository on branch master. — probe: `/usr/bin/git --version && /usr/bin/git rev-parse --abbrev-ref HEAD`
- node v24.15.0 and npm 11.14.1 exist but are deliberately unused — the front end is dependency-free vanilla JS with no build step. — probe: `command -v node; command -v npm`
- docker 29.1.3 and make 4.3 exist but are not used; the app runs directly from the interpreter. — probe: `command -v docker; command -v make`
- cargo and go are ABSENT, which is irrelevant to this Python-only run. — probe: `command -v cargo || echo ABSENT; command -v go || echo ABSENT`
- No headless browser or browser-automation driver is available, so UI behaviour cannot be verified by driving a real browser; UI checks are static-content assertions plus HTTP-level end-to-end tests. — probe: `command -v chromium || command -v google-chrome || command -v firefox || echo 'no browser ABSENT'`
- Loopback networking is usable and ports in the 8731-8735 range are free for acceptance checks (each check binds its own port and its own temp store file). — probe: `/home/edward/Projects/build-harness/.venv/bin/python -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',8731)); print('bind OK', s.getsockname()); s.close()"`
