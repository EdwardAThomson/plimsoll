## 2026-07-30 — i_d58c9ac01b61 — Create the static front end under todoapp/static/ (index.html plus CSS and JS, all local) that renders the task list and wires up add, toggle-done, edit, delete and all/active/done filtering against the JSON API, with no external network references.

Committed and re-verified.

**COMMIT note for the next step (item i_d58c9ac01b61 — COMPLETE)**

COMMIT
- `07df296` — `r_2bafbad92ca9: static front end (index.html, app.js, styles.css)`
- On branch `master`, per the frozen ASSUMPTIONS.md choice to commit in place on the current branch (branching/new-repo was explicitly rejected). Follows the existing `r_<run_id>: <desc>` convention from `fb8da5e`.
- Contents: exactly the 3 intended files, +489/-0. Nothing outside `todoapp/static/` was staged; no untracked leftovers; no `__pycache__` (this item added no `.py` files).
- Working tree is clean (`git status --porcelain` empty).

POST-COMMIT VERIFY
Both commands re-run after the commit: `OK static checks=3` and `OK no-external checks=3`, exit 0. Negative controls were already confirmed failing in the EXECUTE step, so both assertions are live.

CARRY-FORWARD FOR i_cbb722f99039 (server.py) — the front end fixes these contracts
1. `GET /` → serve `index.html` with `Content-Type: text/html`.
2. Assets are fetched at absolute `/static/styles.css` and `/static/app.js` — needs a `/static/<name>` route into `todoapp/static/` with the path-escape guard, serving `text/css` and `text/javascript`.
3. `DELETE /api/tasks/<id>` is sent with no body and no `Content-Type` — don't require either; an empty 204 is handled.
4. Client surfaces `data.error` / `data.message` from JSON error bodies, falling back to `Request failed (<status>)`; `{"error": "..."}` on 4xx reads best but any shape works.
5. No favicon is linked, so browsers will still probe `/favicon.ico` — return a plain 404, no traceback.

OUTSTANDING BLOCKERS (unchanged, not touched by this item)
- `todoapp/__init__.py` does not exist. This item didn't need it, but i_cbb722f99039's verify runs `import todoapp.server`, so that step must create the package init.
- i_5a77223a8f88 (`todoapp/store.py`) is still sticky-blocked, so `store.py` is absent. i_cbb722f99039 declares it as a dependency and needs a store to import. Worth flagging to whoever schedules next: that item's failure was a malformed precondition probe (the harness fed heredoc body lines to `command -v`), not a defect in the intended store code — so the store work itself is still undone and unattempted, and the server item cannot fully land until it exists.

