# Subject integrity baseline

Subject tree (read-only, outside the run root, never modified or copied in):
`/home/edward/Projects/scratch/spec-audit-subject`

## Pinned commit

| Field | Value |
|---|---|
| HEAD commit | `2df7aabc7d65e9d562950249f22264f993534ca9` |
| HEAD tree | `a02e2efdf1cfddf9200c7951eb1aaa0c1b70bede` |
| Working tree | clean (`git status --porcelain` empty) |

Re-check command:

```
git -C /home/edward/Projects/scratch/spec-audit-subject rev-parse HEAD | grep -q '^2df7aab' \
  && test -z "$(git -C /home/edward/Projects/scratch/spec-audit-subject status --porcelain)" \
  && echo BASELINE_INTACT
```

## Specification blob hashes

| Blob | Path | Lines |
|---|---|---|
| `a795a80883cf5214eb840f7800ce721ab4df2aca` | `SPEC.md` | 1375 |
| `062d23d91339476fb1e6eb33ac9f400431e301b8` | `SCHEMA.md` | 372 |

## Implementation blob hashes

All 34 tracked files, verbatim from `git ls-tree -r HEAD` at the pinned commit.

```
fea7958ef6b5f9ecc640300661e67c86e4fcdf37 build_harness/__init__.py
88c381ccbc210a9258152a568b8f29710bc14c7e build_harness/audit.py
33c67731ec07b90987182a33b041497d738e5823 build_harness/bounds.py
7bcf49c436a5ebe4e69eaa028e14d68a9ad86fc8 build_harness/cli.py
c1798f3c70325a45eed9e99547feee39871f3e92 build_harness/db.py
a45aeae34bf46651dba32b19ddf1325c1dc064a5 build_harness/delegate_backend.py
80e567b1ae8f79ab665d79b3be52e751390eeb74 build_harness/detached.py
3a2c5e131d195e082dac4d03d7caa9b9cf3465f2 build_harness/e2e_closed.py
2d54a50ef1c717abd13b19f5563bed8963f52707 build_harness/e2e_closed_delegate.py
74dfa5deafbaa24b85f782dc03b5b125ae307ccc build_harness/e2e_open.py
1c830e5a1fd48ff9808409ff52e5875e18d788a0 build_harness/environment.py
4c4ba626ccdf4b683adf929631220986975aef96 build_harness/events.py
9eed90a0b70d5d6ab67d33c6ea253d3b7844c4f7 build_harness/executor.py
f8d62db1d40cdab0717e2fbf912188b9c6a8d7b3 build_harness/faux_backend.py
ac4336e64ded22906465f159550b151f848b566c build_harness/findings.py
64e34620aa56064cf06b4f8cc0e6a8a10a642294 build_harness/inhibit.py
04c55a6542d8ec4cdfdfd73271bffcc10bff9a6f build_harness/interpret.py
b2862b9ab80f26dcf7efb3a2463a66d1ea15f354 build_harness/lifecycle.py
a2d03a20aadcb112c192373cba4d9d6454ce92d0 build_harness/live_backend.py
509c94ad26f91704550a0ede7145eae68c86c277 build_harness/loop.py
b20437b4b735ea8503494ae533b3f75cffc99135 build_harness/plan.py
c451dbb157f11d5faaf452f5b15ed416f66b20f7 build_harness/presets.py
969757d3624aca5c41f5a5becf9e99c4185ee54e build_harness/progress.py
9e09dd137777495a0a598ccaf43d9cd3ccd90dbb build_harness/queue.py
03d1463e93779c8ad977a6d64d05ca8e369faad3 build_harness/receipts.py
9b6d6928aeb979833cf01d4ec30b624ad23d8d2d build_harness/safety.py
91d98ec6868c8d9c9c13839ebd85e972d525ddd0 build_harness/scope.py
e22cce1ecf7a790740144e83cf76a824be9dd20f build_harness/smoke_delegate.py
257018b1060621379e75988ab26ea118b919bf92 build_harness/smoke_live.py
050632194b533c48f5914850ad2f732603e2e7d2 build_harness/stall.py
ffa79463275d2ca7bf6b0633bb4b202bc7e0fd31 build_harness/survey.py
4bbf0fd2991c9467612956814e573ce37b1d5f67 build_harness/toolchain.py
823467e2925a950b2f4b7ff87349022fad3e94bd build_harness/turn.py
86ba52c630629d08b097c66ed0eea0af5ce74bc9 build_harness/watcher.py
```

Any future divergence evidence cites these blobs. If a re-check shows a
different HEAD, tree, or a dirty status, every line reference already recorded
becomes suspect and must be re-derived.
