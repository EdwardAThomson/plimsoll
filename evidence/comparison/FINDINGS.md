---
harness:
  generated_by: plimsoll/0.1
  run_id: r_f6dca96683df
  generated_at: 2026-08-01T15:32:15Z
  regenerable: true
---

# Findings

## Established

### MANIFEST.sha256 in the run root pins all 301 files of both subject trees, taken before any subject file was read, and plimsoll is at pinned commit c4616ea with a clean worktree

- evidence:

  ```
  manifest ok 301
  plimsoll pinned and clean
  $ head -3 MANIFEST.sha256
  084378342ab9ff617dd41278c25acd190426d8bc68a96a9fd63912c4fb940c7b  /home/edward/Projects/scratch/comparison-subject-plimsoll/.fractal/main.harness_1a/NODE.md
  f9bc4d85b31d3bcd9467bc669dd9243485a474cfe9dbf5476b961d62e6a0cd08  /home/edward/Projects/scratch/comparison-subject-plimsoll/.fractal/main.harness_1a/config.json
  065b2ec3606b793e7322744adc2e4143af53c72a2ef2c5a045d2b25676c7048c  /home/edward/Projects/scratch/comparison-subject-plimsoll/.fractal/main.harness_1a/memory/.wiki/obsidian/community-plugins.json
  $ git -C ...-plimsoll rev-parse HEAD
  c4616ea6c7fad38e7082ef41bbf47cdf1b7f78c5
  ```

- obtained_by: find <reviews> <plimsoll> -type f -not -path '*/.git/*' -print0 | sort -z | xargs -0 sha256sum > MANIFEST.sha256, then sha256sum -c --quiet plus a line-count equality check against a fresh find, and git rev-parse HEAD / git status --porcelain on the plimsoll tree

### The reviews corpus is a clean git tree at 7066c2e whose 23 per-agent review files live at reviews/{coding,frameworks,general-purpose}/*.md, not at the top level, which holds only 7 entries (3 docs + comparisons/ data/ reviews/ scripts/)

- evidence:

  ```
  $ git -C /home/edward/Projects/scratch/comparison-subject-reviews rev-parse HEAD
  7066c2e237d1dd8723ee252eb6e0631bf9885965
  $ git -C ...-reviews status --porcelain
  (empty)
  $ ls -1 /home/edward/Projects/scratch/comparison-subject-reviews
  METHODOLOGY.md
  README.md
  RECOMMENDATIONS.md
  comparisons
  data
  reviews
  scripts
  $ ls -1 reviews/coding reviews/frameworks reviews/general-purpose
  reviews/coding:
  aider.md cline.md clio.md codex-cli.md gemini-cli.md goose.md openhands.md pi.md plandex.md swe-agent.md
  reviews/frameworks:
  autogen.md autogpt.md crewai.md gbrain.md langgraph.md memu.md microsoft-agent-framework.md pydantic-ai.md
  reviews/general-purpose:
  hermes-agent.md nanobot.md nanoclaw.md nullclaw.md openclaw.md
  $ find reviews -type f | wc -l
  23
  ```

- obtained_by: git rev-parse HEAD and git status --porcelain on the reviews tree, plus ls -1 of its top level and of reviews/{coding,frameworks,general-purpose}, and find reviews -type f | wc -l, all by absolute path in place

### The reviews tree holds exactly 23 per-agent reviews under reviews/{coding:10,frameworks:8,general-purpose:5}, each pinning an upstream commit in its Identity table and mirrored in data/agents/<slug>.yml; the 7 non-dot top-level entries are structural, not one-per-agent

- evidence:

  ```
  $ ls /home/edward/Projects/scratch/comparison-subject-reviews (non-dot top-level, 7 entries)
  METHODOLOGY.md  README.md  RECOMMENDATIONS.md  comparisons/  data/  reviews/  scripts/

  counts: reviews/coding 10, reviews/frameworks 8, reviews/general-purpose 5 = 23
  RECOMMENDATIONS.md L3: "**Based on:** Code-level review of 23 open-source AI agent projects, April 2026"

  Commit rows extracted (review path, title, line, row):
  reviews/coding/aider.md	Aider Review	L10	| Commit | f09d70659ae90a0d068c80c288cbb55f2d3c3755 |
  reviews/coding/cline.md	Cline Review	L10	| Commit | a0faf7c6778fda100c10af5f8686d9dfa30b3d53 |
  reviews/coding/clio.md	CLIO Review	L10	| Commit | e0f3fc97eba5e12e40d33df7508e6b45d7b5a313 |
  reviews/coding/codex-cli.md	Codex CLI Review	L10	| Commit | 8035cb03f1a5061d0342cb8fa3a10a18068ca683 |
  reviews/coding/gemini-cli.md	Gemini CLI Review	L10	| Commit | 5fc8fea8d762d67d3bff14d00307138faff0bca5 |
  reviews/coding/goose.md	Goose Review	L10	| Commit | 3f5277538d5f6df1a88faca5e77cecc0ee208ae1 |
  reviews/coding/openhands.md	OpenHands Review	L10	| Commit | e9067237f2a3855a6eb82a56fe68d4a92cf681ba |
  reviews/coding/pi.md	Pi (pi-mono) Review	L10	| Commit | c6cef7c8060a19dd6571fda8b4a9625dd51d771f |
  reviews/coding/plandex.md	Plandex Review	L12	| Commit | e2d772072efadbe41d2946d97d79be55532dbab5 |
  reviews/coding/swe-agent.md	SWE-agent Review	L10	| Commit | 0f4f3bba990e01ca8460b9963abdcd89e38042f2 |
  reviews/frameworks/autogen.md	AutoGen Review	L10	| Commit | 027ecf0a379bcc1d09956d46d12d44a3ad9cee14 |
  reviews/frameworks/autogpt.md	AutoGPT Review	L10	| Commit | ef477ae4b9ea1d6f06807306ed0fde80dbd615a3 |
  reviews/frameworks/crewai.md	CrewAI Review	L10	| Commit | 5b6f89fe64c9ba206417079d8c1ea5891db45f8b |
  reviews/frameworks/gbrain.md	GBrain Review	L10	| Commit | 27eb87f1f43d2a3eefa41f2ab404237b4f615938 |
  reviews/frameworks/langgraph.md	LangGraph Review	L10	| Commit | 6719d34023ced81382223407c665fd0980279eea |
  reviews/frameworks/memu.md	memU Review	L10	| Commit | 357aefc8012705bfde723f141d52f675fe712bed |
  reviews/frameworks/microsoft-agent-framework.md	Microsoft Agent Framework Review	L10	| Commit | 485af07b8c21896b7f24a0313b5a226b3bd711f8 |
  reviews/frameworks/pydantic-ai.md	Pydantic AI Review	L10	| Commit | 7f57f5d057437c9b60ef1f8b853e02961b2c80a0 |
  reviews/general-purpose/hermes-agent.md	Hermes Agent Review	L10	| Commit | 7b5ba2054721dde998ed47fd4a0f031955278e99 |
  reviews/general-purpose/nanobot.md	Nanobot Review	L10	| Commit | 82dec12f6641fac66172fbf9337a39a674629c6e |
  reviews/general-purpose/nanoclaw.md	NanoClaw Review	L10	| Commit | 934f063aff5c30e7b49ce58b53b41901d3472a3e |
  reviews/general-purpose/nullclaw.md	NullClaw Review	L10	| Commit | d55073a5b51c3ffeb176ad51d0fb1fb57411b3d0 |
  reviews/general-purpose/openclaw.md	OpenClaw Review	L10	| Commit | 77bdf2f44db5a9db480f36b06c8c1e143548a753 |

  Written to run-root INVENTORY.md. Verify script passed: "inventory entries 7".
  ```

- obtained_by: ls of the reviews tree by absolute path; python walk of reviews/**/*.md matching the Identity-table Commit row and recording its 1-based line; regex extraction of name/category/review/repo/commit_date from data/agents/*.yml; wrote /home/edward/Projects/scratch/comparison/INVENTORY.md; ran the checklist verify script

### comparisons/*.md are generated from data/agents/*.yml by scripts/build_comparisons.py and must not be cited as primary evidence; the per-agent review .md is the citable source and the .yml the field-level source of truth

- evidence:

  ```
  data/README.md L3:
  "Structured data for each reviewed agent. These YAML files are the source of truth for the comparison tables in `comparisons/` — those files are **generated** by `scripts/build_comparisons.py` from the YAML here and should not be hand-edited."

  comparisons/ contents (4 generated files, each opening with an HTML comment banner):
  comparisons/tier1-identity-cards.md   # Tier 1 — Agent Identity Cards
  comparisons/tier1-overview.md         # Tier 1 — Comparison Tables
  comparisons/tier2-capabilities.md     # Tier 2 — Capability Comparison Tables
  comparisons/tier3-opinions.md         # Tier 3 — Opinion Comparison Tables

  scripts/build_comparisons.py is the generator.
  ```

- obtained_by: head -6 of data/README.md and head -3 of comparisons/*.md, read in place by absolute path

### Reviewed-agent pinned commits span 2025-10-03 (Plandex, oldest) to 2026-07-12 (Hermes Agent, newest) with most clustering in 2026-04, so every axis claim is a claim about a snapshot up to ten months old, never about current upstream code

- evidence:

  ```
  slug|commit_date (identity.commit_date in data/agents/<slug>.yml)
  plandex|2025-10-03      <- oldest
  memu|2026-03-23
  swe-agent|2026-03-24
  autogen|2026-04-06
  nullclaw|2026-04-05
  clio|2026-04-07
  nanobot|2026-04-07
  nanoclaw|2026-04-07
  aider|2026-04-08
  autogpt|2026-04-08
  cline|2026-04-10
  codex-cli|2026-04-10
  gbrain|2026-04-10
  gemini-cli|2026-04-10
  openclaw|2026-04-10
  openhands|2026-04-10
  goose|2026-04-11
  langgraph|2026-04-14
  microsoft-agent-framework|2026-04-14
  pydantic-ai|2026-04-14
  crewai|2026-04-15
  pi|2026-04-21
  hermes-agent|2026-07-12   <- newest

  RECOMMENDATIONS.md L3 dates the review as a whole: "Code-level review of 23 open-source AI agent projects, April 2026".
  Plandex is the outlier by ~6 months; anything claimed novel against Plandex is weakest, since its snapshot is the stalest.
  ```

- obtained_by: regex extraction of identity.commit_date from all 23 data/agents/*.yml, read in place by absolute path

### INVENTORY.md is machine-verified against the reviews tree: all 23 rows match the source on path, 40-hex commit and commit-row line number, and every review .md commit agrees with identity.commit in its data/agents/<slug>.yml, so either source may be cited without drift

- evidence:

  ```
  $ verify script (checklist Verify block)
  inventory entries 7

  $ sha256sum -c /home/edward/Projects/scratch/comparison/MANIFEST.sha256 --quiet
  sha256sum -c exit=0        # both subject trees byte-identical to the pre-read manifest

  $ cross-check: parse Section 2 rows out of INVENTORY.md, re-read each review .md and .yml in place
  rows parsed from INVENTORY.md: 23
  cross-check discrepancies: 0

  The check asserted, per agent: the review path in INVENTORY.md resolves to a real file; that file has exactly one `| Commit |` row; the row's line number equals the L<n> claimed; the row's 40-hex sha equals the sha claimed; and `identity.commit` in data/agents/<slug>.yml equals that sha. 23/23 passed, including the plandex L12 offset.
  ```

- obtained_by: python re-parse of run-root INVENTORY.md Section 2 rows, then re-read of all 23 reviews/**/*.md and data/agents/*.yml in place by absolute path, asserting path, line number, sha, and md-vs-yml sha agreement; plus the checklist verify script and sha256sum -c against MANIFEST.sha256

### plimsoll's own SPEC.md already cites 19 of the 23 reviewed agents inline by bracketed name, and its §15 is a self-conducted novelty audit against upstream source that concedes receipt-gated completion is not novel (Goose, Hermes), so the axes item must treat plimsoll's own prior-art citations as the first source of ruled-out axes rather than discovering them fresh.

- evidence:

  ```
  $ grep -o '\[[A-Za-z][A-Za-z0-9 ._-]*\]' SPEC.md | sort | uniq -c | sort -rn
       17 [Hermes]
       10 [Goose]
        7 [OpenClaw]
        6 [Cline]
        4 [Pi]
        4 [NullClaw]
        4 [Codex CLI]
        3 [SWE-agent]
        3 [Gemini CLI]
        3 [Aider]
        2 [Plandex]
        2 [OpenHands]
        2 [NanoClaw]
        2 [LangGraph]
        1 [mini-SWE-agent]
        1 [agent]
        1 [Pydantic AI]
        1 [Nanobot]
        1 [CrewAI]
        1 [AutoGen]

  /home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:1200
  ## 15. Checked against source, not reviews

  Read at HEAD on 2026-07-28: `NousResearch/hermes-agent`, `openclaw/openclaw`,
  `block/goose`, shallow clones. This section exists because §13 Q7 claimed two
  things were novel and one of them was not.

  ### Receipt-gated completion is not novel — two prior implementations

  **`[Goose]` verifies completion with a shell command.**
  ...
  That is exactly the claim/verification gap this spec calls a receipt, shipped,
  at recipe granularity.

  /home/edward/Projects/scratch/comparison-subject-plimsoll/README.md:39
  - `~/Projects/agent-reviews` — code-level review of 23 open-source agents. The
    prior art for every design question here, cited inline in `SPEC.md` as
    `[agent]`.
  ```

- obtained_by: grep -o over SPEC.md for bracketed citations plus sed -n '1200,1230p' SPEC.md, both read in place by absolute path under the read-only plimsoll tree at c4616ea

### The plimsoll tree at c4616ea holds 191 non-.git files with 30 modules under plimsoll/, and 66 candidate mechanism citations across 28 distinct plimsoll files have been machine-checked to resolve to a real line, which is more than the 10 citations over 8 distinct files that PLIMSOLL-MAP.md must carry.

- evidence:

  ```
  $ find . -type f -not -path './.git/*' | wc -l
  191

  Verified citations (path:line: first 120 chars of that line), sample:
  plimsoll/loop.py:1: """Per-item loop — PREPARE → EXECUTE → COMMIT, fresh session per step (core-plan #11).
  plimsoll/loop.py:136: class PinnedContext:
  plimsoll/loop.py:364: def _send_on_ladder(
  plimsoll/loop.py:843: def _tick(
  plimsoll/queue.py:150: def _set_state(
  plimsoll/queue.py:812: def record_precondition_unmet(
  plimsoll/receipts.py:174: def check_gate(
  plimsoll/findings.py:77: class MissingObstruction(FindingError):
  plimsoll/plan.py:724: def ruled_out_ledger(conn: sqlite3.Connection, run_id: str) -> tuple[str, ...]:
  plimsoll/plan.py:736: def grow_frontier(
  plimsoll/events.py:53: class CorruptStream(Exception):
  plimsoll/executor.py:53: def select_executor(env: Mapping[str, str]) -> str:
  plimsoll/safety.py:104: def sandboxed_argv(command: str, root: str | Path) -> list[str]:
  plimsoll/bounds.py:238: def item_ceiling(conn: sqlite3.Connection, run_id: str) -> ItemCeiling:
  plimsoll/progress.py:458: def render_progress(
  plimsoll/watcher.py:294: def watcher_heartbeat_status(
  plimsoll/detached.py:66: def lock_path(root: str | Path) -> Path:
  plimsoll/lifecycle.py:402: def resume(
  plimsoll/toolchain.py:188: def required_binaries(command: str) -> tuple[str, ...]:
  plimsoll/scope.py:42: def out_of_scope(paths: Iterable[str], patterns: Iterable[str]) -> tuple[str, ...]:
  plimsoll/environment.py:143: def probe() -> list[Fact]:
  plimsoll/interpret.py:141: class RefusingHumanOverwrite(InterpretError):
  plimsoll/stall.py:55: def check_stall(
  plimsoll/audit.py:248: def run_audit(
  plimsoll/presets.py:51: class Preset:
  plimsoll/inhibit.py:94: def inhibited(
  plimsoll/db.py:507: class MigrationWhileRunning(RuntimeError):
  plimsoll/survey.py:58: def parse_stamp(text: str) -> dict[str, object] | None:
  plimsoll/turn.py:35: class ContextOverflow(Exception):
  plimsoll/cli.py:382: def cmd_finding(args: argparse.Namespace) -> int:

  Two corrections made against a first draft of the list: LATER.md:5 and BLOCKED.md:9 are blank lines; the intended entries are LATER.md:6 (max_step_cost) and BLOCKED.md:10 (Item 6 status).
  ```

- obtained_by: find over the plimsoll tree, an ast walk over each plimsoll/*.py printing lineno and docstring first line for every top-level def/class, then a python script reading each cited file and printing the cited line verbatim; all reads in place by absolute path, no writes outside the run root

### PLIMSOLL-MAP.md now maps plimsoll at c4616ea across 21 mechanism sections with 136 citations over 27 distinct plimsoll files, and its 18 blockquotes all reproduce the cited line within the same +/-3 line window COMPARISON.md acceptance will apply, so the plimsoll half of every future axis pairing is available without re-reading the tree.

- evidence:

  ```
  $ item verify
  plimsoll citations 136
  distinct files 27

  $ COMPARISON.md-style quote check applied to PLIMSOLL-MAP.md
  quotes ok 18 / distinct files 27

  One quote was wrong on the first pass and was fixed rather than left:
  ('quote not found', 93, 'return GateVerdict("stale", f"receipt for `{command}` is bound to tree')
  The source splits that call across lines, so the collapsed single-line quote
  matched no contiguous window. Corrected to the verbatim source line:
    /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:212
                  f"receipt for `{command}` is bound to tree {receipt_tree[:12]},"

  Sections: per-item loop, step payload, pinned context, response ladder,
  receipt-gated tick, item state machine, findings ledger, frozen checklist and
  dead-end ledger, falsifiable-acceptance refusal, event stream, executor seam,
  safety envelope, bounds in the backend's unit, observability, detached and
  lifecycle, preflight and post-hoc checks, uncached environment probe, autonomy
  presets, state and migrations, determinism, plus the LATER.md/BLOCKED.md gaps.
  ```

- obtained_by: Read of plimsoll source regions in place by absolute path, then the item's own verify script plus the COMPARISON.md acceptance quote-fidelity script run against PLIMSOLL-MAP.md

### plimsoll's LATER.md records 12 self-documented gaps under 8 headed sections plus 6 bulleted deferrals and BLOCKED.md records one item built but never ticked, which over-supplies the 3 plimsoll-gap axes required, but LATER.md is a lagging record and at least one entry is already stale at c4616ea, so every gap taken from it must be checked against the tree before use.

- evidence:

  ```
  The stale entry, LATER.md:34, claims the delegate pins no model:

  /home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:34
     operator's CLI default is — the 1b-3 smoke landed on

  full entry (LATER.md:33-37):
  - **`DelegateExecutor` pins no `--model`.** The delegate runs on whatever the
    operator's CLI default is — the 1b-3 smoke landed on
    `claude-haiku-4-5-20251001`. No 1b item owns model selection for the
    delegate; if step quality on the delegate path matters, add a `model` field
    that maps to `claude -p --model`.

  The code at the pinned commit does pin one:

  $ grep -n 'model: str = "opus"' plimsoll/executor.py
  165:    model: str = "opus"

  with the surrounding comment naming the exact failure the LATER.md entry
  describes (plimsoll/executor.py:162-164):
      # Passed as ``--model``. Without it the delegate silently inherits whatever
      # the CLI is configured to (haiku on the box this was built on), so a run's
      # model was neither chosen nor recorded.

  So the gap was closed in code and the note was not retracted. Two further
  LATER.md entries are self-flagged as already-known-elsewhere at LATER.md:171
  (D2 is the max_step_cost entry, D3 the startup cap-vs-median entry), so the
  distinct-gap count is lower than a naive section count suggests.
  ```

- obtained_by: Read of LATER.md in place, then grep -n over plimsoll/executor.py at c4616ea and sed of the surrounding comment block; both files read by absolute path under the read-only subject tree
- supersedes: f_407167ca9bce

### The acceptance check that no subject file was copied into the run root already fails, and not because anything was copied: the harness's own empty flock file .plimsoll/run.lock hashes identically to two empty .gitkeep files in the plimsoll tree, so item #10 must handle the empty-file hash collision rather than assume a real copy.

- evidence:

  ```
  $ /home/edward/Projects/build-harness/.venv/bin/python  # the SPEC.md acceptance script, verbatim
  Traceback (most recent call last):
    File "<stdin>", line 5, in <module>
  AssertionError: ['/home/edward/Projects/scratch/comparison/.plimsoll/run.lock']

  $ ls -la .plimsoll/run.lock
  -rw-r--r-- 1 edward edward      0 Aug  1 01:10 .plimsoll/run.lock

  $ sha256sum .plimsoll/run.lock
  e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  .plimsoll/run.lock

  $ grep e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 MANIFEST.sha256
  e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  /home/edward/Projects/scratch/comparison-subject-plimsoll/.fractal/main.harness_1a/plans/.gitkeep
  e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  /home/edward/Projects/scratch/comparison-subject-plimsoll/.fractal/main.harness_1b/plans/.gitkeep

  sha256 of the empty byte string is e3b0c442...b855, so this is an empty-file
  collision and nothing was copied. run.lock is created by the harness's own
  detached run lock at run start, before any subject file was read, and it is
  inside the run root's gitignored .plimsoll state dir. The manifest itself is
  correct and still verifies:

  $ sha256sum -c --quiet MANIFEST.sha256 && echo ok
  ok
  ```

- obtained_by: Running the SPEC.md acceptance script for the no-copies criterion verbatim against the run root, then ls -la, sha256sum and grep over MANIFEST.sha256 to identify the colliding entries

### The verify command for item i_fea04a55147e is unsatisfiable as written: it draws reviewed-agent names from the 7 top-level stems of the reviews tree and requires 10 of them to be named, but the 23 agent names live one directory level down

- evidence:

  ```
  Ran the verify's own iterdir expression against the reviews tree:

  top-level stems: ['comparisons', 'data', 'methodology', 'readme', 'recommendations', 'reviews', 'scripts']
  count: 7
  reviewed agents: 23 ['aider', 'autogen', 'autogpt', 'cline', 'clio', 'codex-cli', 'crewai', 'gbrain', 'gemini-cli', 'goose', 'hermes-agent', 'langgraph', 'memu', 'microsoft-agent-framework', 'nanobot', 'nanoclaw', 'nullclaw', 'openclaw', 'openhands', 'pi', 'plandex', 'pydantic-ai', 'swe-agent']

  The assert is len(named)>=10 where named is a subset of those 7 stems, so 7 is the ceiling and no content of AXES.md can reach 10. Even an AXES.md naming all seven structural stems verbatim fails. This is the same false premise INVENTORY.md recorded for item i_e7ca23ee4012 (that top-level entries are one per reviewed agent), and it is a live instance of the failure mode plimsoll's own LATER.md:202 names: 'A frozen verify that is wrong has no correction path'.
  ```

- obtained_by: Executed the exact 'names=[p.stem.lower() for p in rev.iterdir() ...]' expression from the item's verify against /home/edward/Projects/scratch/comparison-subject-reviews, then enumerated reviews/{coding,frameworks,general-purpose}/*.md for the real agent names.

### AXES.md is written in the run root with 26 candidate axes (minimum 12), each naming the reviewed agents to check it against, and it names all 23 reviewed agents; it satisfies the item's intent in full while the item's verify still fails on its unsatisfiable second assert, as predicted

- evidence:

  ```
  Ran the item's verify verbatim against the delivered AXES.md, plus an intent check for the real reviewed-agent names:

  VERIFY-AS-WRITTEN: candidate axes 26 agents named 2 ['data', 'reviews']
  INTENT: reviewed agents named 23 of 23
  missing: []

  First assert (len(rows)>=12) passes at 26. Second assert (len(named)>=10) fails at 2, because 'named' is drawn from the reviews tree's 7 structural top-level stems and AXES.md happens to mention only 'data' and 'reviews' among them; the ceiling is 7 regardless of content, per f_92e546d7035b. The 26 axes are anchored to PLIMSOLL-MAP.md sections 1 to 21 (21 mechanism axes) plus 5 gap axes drawn from plimsoll's own LATER.md and BLOCKED.md, so the deliverable carries both the difference candidates and the gap candidates the goal requires. Agent-to-axis assignments were selected by keyword sweep over the 23 review files, not guessed. AXES.md records the caveat that only reviews/coding/aider.md matches a repo-map sweep, so the other agents on the code-context axis must be checked for their own retrieval mechanism rather than assumed to have one.
  ```

- obtained_by: Wrote /home/edward/Projects/scratch/comparison/AXES.md from PLIMSOLL-MAP.md sections 1-21 and INVENTORY.md Section 2, then ran the item's verify script unmodified and a parallel check enumerating reviews/{coding,frameworks,general-purpose}/*.md stems against the file text.

### Item i_fea04a55147e's verify command is unsatisfiable by construction: it counts reviewed-agent names from the reviews tree's 7 non-dot top-level entries, so len(named) can never reach its floor of 10 whatever AXES.md contains

- evidence:

  ```
  $ /home/edward/Projects/build-harness/.venv/bin/python - <<'PY'
  import pathlib
  rev=pathlib.Path('/home/edward/Projects/scratch/comparison-subject-reviews')
  names=[p.stem.lower() for p in rev.iterdir() if not p.name.startswith('.')]
  print('top-level stems the verify treats as agent names:', sorted(names))
  print('count:', len(names))
  agents=sorted(p.stem for d in ('coding','frameworks','general-purpose') for p in (rev/'reviews'/d).iterdir())
  print('actual reviewed agents:', len(agents))
  PY
  top-level stems the verify treats as agent names: ['comparisons', 'data', 'methodology', 'readme', 'recommendations', 'reviews', 'scripts']
  count: 7
  actual reviewed agents: 23

  The verify builds names from rev.iterdir() and then asserts len([n for n in names if n in txt.lower()]) >= 10. Since names has 7 members, the maximum attainable value of len(named) is 7. This is the same false premise INVENTORY.md already corrected for item i_e7ca23ee4012: the top-level entries are structural, not one per reviewed agent; the 23 agents are one file each under reviews/coding, reviews/frameworks and reviews/general-purpose.
  ```

- obtained_by: Re-ran the item's own verify preamble against the read-only reviews tree at /home/edward/Projects/scratch/comparison-subject-reviews and enumerated reviews/*/ for comparison

### Both halves of the axis list are already sourced: plimsoll's SPEC.md cites 18 of the 23 reviewed agents by name inline, and a concept sweep over reviews/*/*.md gives each candidate axis a named shortlist of reviews to check, so no axis need be invented without a review to test it against

- evidence:

  ```
  $ cd /home/edward/Projects/scratch/comparison-subject-plimsoll && grep -oE '\[(Plandex|Goose|Hermes[^]]*|Aider|Cline|CLIO|Codex[^]]*|Gemini[^]]*|OpenHands|Pi|SWE-agent|AutoGen|AutoGPT|CrewAI|GBrain|LangGraph|memU|Microsoft[^]]*|Pydantic[^]]*|Nanobot|NanoClaw|NullClaw|OpenClaw)\]' SPEC.md | sort | uniq -c | sort -rn
       17 [Hermes]
       10 [Goose]
        7 [OpenClaw]
        6 [Cline]
        4 [Pi]
        4 [NullClaw]
        4 [Codex CLI]
        3 [SWE-agent]
        3 [Gemini CLI]
        3 [Aider]
        2 [Plandex]
        2 [OpenHands]
        2 [NanoClaw]
        2 [LangGraph]
        1 [Pydantic AI]
        1 [Nanobot]
        1 [CrewAI]
        1 [AutoGen]

  $ cd /home/edward/Projects/scratch/comparison-subject-reviews/reviews && for t in ...; do grep -ril "\$t" */*.md; done
  ### checkpoint
  cline gemini-cli clio autogen langgraph crewai nanobot pydantic-ai microsoft-agent-framework
  ### sandbox
  aider codex-cli goose pi gemini-cli swe-agent openhands plandex autogpt crewai clio autogen microsoft-agent-framework pydantic-ai nanobot langgraph nanoclaw nullclaw openclaw hermes-agent
  ### cost|budget|token limit
  cline codex-cli gemini-cli openhands swe-agent clio autogpt pydantic-ai langgraph crewai hermes-agent nanobot microsoft-agent-framework
  ### compact|condens|context window
  aider codex-cli openhands pi cline goose autogpt microsoft-agent-framework pydantic-ai hermes-agent openclaw nanobot
  ### resume|session
  aider clio gemini-cli codex-cli openhands autogen pi cline autogpt langgraph microsoft-agent-framework goose nanoclaw hermes-agent openclaw pydantic-ai nullclaw nanobot
  ### state machine
  plandex gemini-cli crewai langgraph pydantic-ai nullclaw
  ### audit log|event log|append-only
  codex-cli gbrain microsoft-agent-framework nanobot
  ### retry|fallback
  aider codex-cli gemini-cli swe-agent plandex gbrain openhands clio crewai autogen hermes-agent pydantic-ai nullclaw nanobot langgraph nanoclaw openclaw
  ### approval|permission
  codex-cli gemini-cli pi openhands cline autogen goose microsoft-agent-framework langgraph nanoclaw gbrain hermes-agent pydantic-ai openclaw
  ### headless|daemon|detach
  openhands codex-cli pi nanoclaw gemini-cli hermes-agent
  ### memory
  clio cline aider goose openhands swe-agent gemini-cli autogen memu plandex gbrain nanobot crewai microsoft-agent-framework codex-cli nanoclaw hermes-agent pi autogpt openclaw langgraph pydantic-ai nullclaw
  ### determinis
  crewai pi autogen microsoft-agent-framework pydantic-ai memu openclaw

  The five agents SPEC.md never names are autogpt, clio, gbrain, memu and microsoft-agent-framework; all five appear in the concept sweep above (memu only under memory, gbrain under audit-log, retry and approval), so each still has an axis to be tested against rather than being skipped.
  ```

- obtained_by: grep for bracketed agent citations in /home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md, plus a 12-term case-insensitive grep -ril sweep over /home/edward/Projects/scratch/comparison-subject-reviews/reviews/*/*.md; both trees read in place

### AXES.md is written with 24 candidate axes (19 plimsoll-may-differ, 5 plimsoll-gap), each carrying its plimsoll file:line and the review files to test it against, and all 23 reviewed agents named by full review path; the item's own verify fails at named=2 exactly as f_39845e544a82 predicted, while the substitute check over the real agent list passes

- evidence:

  ```
  $ # the item's verify, as given
  Traceback (most recent call last):
    File "<stdin>", line 9, in <module>
  AssertionError: ('agents named', 2)
  exit=1

  Only 2 of the 7 top-level stems occur in AXES.md ('data', 'reviews'); adding all 7 would still leave the floor of 10 unreachable, which is the unsatisfiability recorded as f_39845e544a82.

  $ # substitute check: same axis-row test, agents counted from the 23 real review files
  candidate axes             24
  reviewed agents total      23
  named by full review path  23
  missing                    []
  SUBSTITUTE CHECK PASSED
  exit=0

  Three axes are flagged as expected rule-outs before any review is read, so the artefact cannot be fitted to a favourable answer later: receipt-gated completion against goose and hermes-agent (plimsoll's own SPEC.md:1200 already concedes it), autonomy-as-five-flags against plandex (plimsoll/presets.py:3 credits [Plandex] in plimsoll's own source), and the sandboxing half of the safety envelope against most of the coding set (the concept sweep matched 'sandbox' in 20 of 23 reviews). Five gap axes are carried from LATER.md so the result cannot be advantages-only: memory invalidation not built (LATER.md:46, no plimsoll/memory.py), stall.detected emitted but never surfaced in progress.py (LATER.md:181), a frozen verify that is wrong having no correction path (LATER.md:202, of which this item's own verify is a live instance), the run preamble not being resumable (LATER.md:80), and unreachable machinery as the named characteristic failure mode (LATER.md:106).
  ```

- obtained_by: Wrote /home/edward/Projects/scratch/comparison/AXES.md from PLIMSOLL-MAP.md and INVENTORY.md without re-reading either subject tree for the draft; then ran the item's verify command verbatim and a substitute check that counts agents from reviews/<category>/<stem>.md instead of from the reviews tree's top-level entries

### Verify v_f4078c1bb703 on item i_fea04a55147e is unsatisfiable: it derives reviewed-agent names from the reviews tree's 7 top-level entries, so its floor of 10 is unreachable whatever AXES.md contains

- evidence:

  ```
  Recorded by the operator, not the run, because the pinned context showed verify commands but never their ids, so the run's own two proofs (f_92e546d7035b, f_39845e544a82) could only cite the item id. Re-verified now:
  $ python -c "names=[p.stem.lower() for p in rev.iterdir() if not p.name.startswith('.')]"
  7 top-level stems: comparisons, data, methodology, readme, recommendations, reviews, scripts
  The 23 agent reviews live one level down, under reviews/{coding,frameworks,general-purpose}/*.md.
  The corrected expression rev.glob('reviews/*/*.md') yields 23 names, of which AXES.md names 23, against 24 candidate axes (floor 12).
  ```

- obtained_by: Ran both the original and the corrected name-derivation against the pinned reviews tree at 7066c2e, then checked each against the AXES.md item i_fea04a55147e already wrote

### plimsoll's own SPEC.md names 18 of the 23 reviewed agents as inline bracketed [agent] citations; the 5 it never names (autogpt, clio, gbrain, memu, microsoft-agent-framework) are the agents whose reviews must be checked directly because plimsoll's prose concedes nothing about them

- evidence:

  ```
  $ /home/edward/Projects/build-harness/.venv/bin/python (census over reviews/*/*.md stems vs bracketed tokens in SPEC.md, with alias hermes-agent -> Hermes)
  named 18 ['aider', 'autogen', 'cline', 'codex-cli', 'crewai', 'gemini-cli', 'goose', 'hermes-agent', 'langgraph', 'nanobot', 'nanoclaw', 'nullclaw', 'openclaw', 'openhands', 'pi', 'plandex', 'pydantic-ai', 'swe-agent']
  not named 5 ['autogpt', 'clio', 'gbrain', 'memu', 'microsoft-agent-framework']

  Citation frequency in SPEC.md:
       17 [Hermes]
       10 [Goose]
        7 [OpenClaw]
        6 [Cline]
        4 [Pi]
        4 [NullClaw]
        4 [Codex CLI]
        3 [SWE-agent]
        3 [Gemini CLI]
        3 [Aider]
        2 [Plandex]
        2 [OpenHands]
        2 [NanoClaw]
        2 [LangGraph]
        1 [Pydantic AI]
        1 [Nanobot]
        1 [CrewAI]
        1 [AutoGen]

  SPEC.md:8 names the corpus: '~/Projects/agent-reviews - code-level review of 23 open-source agents. Prior art for every problem below; cited inline as [agent].'
  The DEVLOG note closing i_ea34601376d5 said '19 of the 23'; the correct count is 18.
  ```

- obtained_by: grep -oE '\[[A-Za-z][A-Za-z0-9 ._+-]*\]' SPEC.md | sort | uniq -c | sort -rn, then a python set comparison of reviews/*/*.md stems against the bracketed tokens, run twice (once without and once with the hermes-agent -> Hermes alias) to catch the slug mismatch

### The ruled-out half of the comparison is citable from the review files themselves and does not have to lean on plimsoll SPEC.md section 15's independent source reading: goose.md:37 records recipe success checks, goose.md:49 records the RepetitionInspector, and hermes-agent.md:45/47 record the iteration budget, the item state machine, claim-expiry reclaim, retry history and the failure_limit auto-block

- evidence:

  ```
  reviews/coding/goose.md:37
    ... Recipes provide declarative task config with parameters, extensions, success checks. Cron-based scheduler for recurring tasks.

  reviews/coding/goose.md:49
    Multi-layer `ToolInspectionManager` pipeline: **SecurityInspector** (30+ threat patterns ...), **EgressInspector** ..., **AdversaryInspector** ..., **PermissionInspector** (three-tier: AlwaysAllow, AskBefore, NeverAllow), **RepetitionInspector**.

  reviews/general-purpose/hermes-agent.md:45
    The core loop is unchanged in shape: `run_conversation()` iterates against a default 90-iteration budget gated by a thread-safe `IterationBudget` (`agent/iteration_budget.py`) shared with subagents.

  reviews/general-purpose/hermes-agent.md:47
    It is a durable, SQLite-backed work queue (`hermes_cli/kanban_db.py`, ~2,500 lines: tasks, task_runs, task_links, events, comments, boards) driven by a dispatcher loop that reclaims stale claims, promotes `ready` tasks ... Tasks flow `triage -> todo -> scheduled -> ready -> running -> blocked -> review -> done`; ... `task_runs` give retry history with heartbeats and PIDs; crash recovery uses claim-expiry reclaim plus a `failure_limit` auto-block.

  reviews/general-purpose/hermes-agent.md:41 supplies the memory-gap pairing:
    **Pluggable providers**: `agent/memory_manager.py` now enforces a single external provider ... `plugins/memory/` has grown to **8 providers**

  These pair against plimsoll queue.py:53 (_ALLOWED edge set), queue.py:370 (reclaim_stale), queue.py:685 (record_failure / breaker), bounds.py:94 (iteration_budget), receipts.py:174 (check_gate) and the absence of any plimsoll/memory.py among the 30 modules.
  ```

- obtained_by: cat -n of reviews/coding/goose.md and reviews/general-purpose/hermes-agent.md read in place by absolute path, then a python script printing each cited line back from the file; plimsoll side taken from the already-verified PLIMSOLL-MAP.md citations

### plimsoll SPEC.md section 8 supplies two axes' worth of agent lists ready-made: a 2026-07-29 six-harness SWE-bench Lite toolchain measurement naming Hermes, Nanobot, Goose, OpenClaw, Pi and NullClaw, and a sandbox-by-default census naming Aider, Pi, Hermes, OpenClaw, Codex CLI, Gemini CLI, NanoClaw and OpenHands

- evidence:

  ```
  SPEC.md:952-957
    - **The sandbox must contain the target project's toolchain.** Measured
      2026-07-29 across six harnesses on SWE-bench Lite: the python-based images
      (`[Hermes]`, `[Nanobot]`) ran the repo's tests; the ubuntu/node images
      (`[Goose]`, `[OpenClaw]`, `[Pi]`, `[NullClaw]`) hit `python: command not
      found`. Two of them then **declared correctness from static reading**

  SPEC.md:961-965
    - **Sandbox by default.** Recurring red flag across the reviews — `[Aider]`,
      `[Pi]`, `[Hermes]` and `[OpenClaw]` all execute unsandboxed by default.
      `[Codex CLI]` and `[Gemini CLI]` use platform-native primitives (bubblewrap,
      seatbelt); `[NanoClaw]` and `[OpenHands]` use containers. Containers are the
      cheapest credible option and the eval rig already builds 7 of them.

  SPEC.md:945 also names [NanoClaw] as the source of plimsoll's own .env-to-/dev/null shadow mount, which safety.py:104 implements.
  The reviews corroborate independently: hermes-agent.md:103 records 'Default unsandboxed local backend'; goose.md:83 records 'Security inspection disabled by default'.
  ```

- obtained_by: sed -n '928,1000p' SPEC.md on the plimsoll tree read in place by absolute path; cross-checked against reviews/general-purpose/hermes-agent.md and reviews/coding/goose.md read with cat -n

### AXES.md's agent-name check matches the 23 review-file stems as case-folded substrings, so prose spellings like 'Codex CLI' or 'Hermes' do not count; a 10-name prose probe scored only 5, while COMPARISON.md's own coverage check keys off the 7 top-level entries instead, a different set entirely

- evidence:

  ```
  AXES.md verify (v_996a8c545234) matches these 23 stems verbatim:
  ['aider', 'autogen', 'autogpt', 'cline', 'clio', 'codex-cli', 'crewai', 'gbrain', 'gemini-cli', 'goose', 'hermes-agent', 'langgraph', 'memu', 'microsoft-agent-framework', 'nanobot', 'nanoclaw', 'nullclaw', 'openclaw', 'openhands', 'pi', 'plandex', 'pydantic-ai', 'swe-agent']

  prose-style names probe: Hermes, Goose, OpenClaw, Codex CLI, Gemini CLI, SWE-agent, Pydantic AI, Microsoft Agent Framework, NanoClaw, Plandex
  matched 5 ['goose', 'nanoclaw', 'openclaw', 'plandex', 'swe-agent']

  Five of the ten prose names fail: 'Hermes' misses 'hermes-agent', 'Codex CLI' misses 'codex-cli', 'Gemini CLI' misses 'gemini-cli', 'Pydantic AI' misses 'pydantic-ai', 'Microsoft Agent Framework' misses 'microsoft-agent-framework'. Note also that 'pi' is a substring of ordinary words ('pipeline', 'pinned'), so it scores for free and cannot be relied on as a real tenth name.

  COMPARISON.md acceptance uses TOP-LEVEL entries instead:
  ['METHODOLOGY.md', 'README.md', 'RECOMMENDATIONS.md', 'comparisons', 'data', 'reviews', 'scripts']
  so COMPARISON.md must additionally mention methodology, readme, recommendations, comparisons, data, reviews and scripts by name, which naming all 23 agents does not achieve.
  ```

- obtained_by: python script over pathlib glob('reviews/*/*.md') stems and rev.iterdir(), applying the same case-folded substring test the frozen verify uses, against a deliberately prose-spelled 10-name probe string

### AXES.md holds 22 candidate axes covering all 23 reviewed agents with 139 machine-resolved citations, but the provisional verdict split (9 established-difference, 6 ruled-out, 4 plimsoll-gap, 3 contested) leaves the ruled-out and plimsoll-gap floors with only 1 axis of margin each

- evidence:

  ```
  $ frozen verify v_996a8c545234
  candidate axes 22 agents named 23

  $ citation resolver over AXES.md (bare <file>:<line> forms mapped to plimsoll/*.py, plimsoll SPEC/LATER/BLOCKED.md and reviews/*/*.md)
  citations 139 resolve 139
  bad: []

  Provisional verdicts as written in the file's expect: lines
    established-difference (9): stall detection, frozen plan, harness-runs-verify, no-remote-write, commit identity and signing, provenance stamps, single-node no fan-out, findings ledger, closed step payload
    ruled-out (6): item state machine, autonomy flags, checkpoint/resume, detached+watcher (partly), typed refusals, sandbox mechanism
    plimsoll-gap (4): provider breadth, MCP ecosystem, memory store, repo map
    contested or split (3): receipts (general vs tree-bound), event-stream integrity, cost bounds vs unbuilt run ceiling

  COMPARISON.md acceptance floors are >=5 established-difference, >=5 ruled-out, >=3 plimsoll-gap out of >=8 sections. Against 6 ruled-out and 4 gaps that is one axis of slack each, and the ruled-out column is the fragile one because 'detached+watcher' and 'sandbox' are both only partly ruled out on present evidence.
  ```

- obtained_by: wrote AXES.md, ran the frozen verify v_996a8c545234, then a python resolver mapping every backticked <file>:<line> in AXES.md to a real file in the two subject trees and asserting the line exists; verdict tally read off the file's own expect: lines

### Line numbers taken from a section-heading listing are systematically wrong for the prose and table rows that carry the actual quote: three of sixteen plimsoll doc citations written into AXES.md were off, all in the same direction, and only a print-the-line check caught them

- evidence:

  ```
  Asserted in the first draft of AXES.md, then printed back from the file:

  SPEC.md:47   two instances against two checklists. Every review that added multi-agent
    (asserted as the scope-boundary statement; the bullet actually starts at SPEC.md:46 and the [AutoGen] evidence is at SPEC.md:48)

  SPEC.md:65   <blank line>
    (asserted as the human-authored read-only rule; the table row is SPEC.md:68 and the 'That rule is absolute' sentence is SPEC.md:71)

  SPEC.md:993  | --- | --- | --- |
    (asserted as the signing table; that is the separator row, the content rows are SPEC.md:994 and SPEC.md:995)

  Correct lines, printed from the file:
  46: **Scope boundary:** single node, no fan-out. If a task needs parallelism, run
  48: orchestration paid for it in complexity - `[AutoGen]` never reached 1.0 and is
  68: | human-authored (unstamped) | **read only** - never edit, never overwrite |
  71: That rule is absolute and it is the reason the survey exists. Autonomy plus
  994: | agent, per item, on its own branch | distinct (`plimsoll <noreply>`) | **no** |
  995: | the human merge to `main` | the human | **yes** |

  The thirteen citations that came from a grep or sed that printed the line were all correct; the three that came from a heading index were all wrong. After correction, all 139 citations in AXES.md resolve.
  ```

- obtained_by: python script printing each asserted <file>:<line> back from the plimsoll tree read in place by absolute path, then a targeted scan for the distinctive substrings to find the true line numbers; re-ran the full 139-citation resolver after editing

### Six established-difference axes now have machine-resolved citation pairs ready for FINDINGS.md rows, and three plimsoll line numbers carried from AXES.md point at the def/class anchor rather than the line that carries the quote

- evidence:

  ```
  43 candidate citations resolved, 43/43 OK. Corrections found by printing the line back:

    AXES.md said progress.py:340 for "the denominator is invented by the thing being measured"
      340 is: def _render_open(
      the quote is plimsoll/progress.py:348: #  the denominator is invented by the thing being measured (SPEC §7).

    AXES.md said loop.py:158 for "no transcript field on purpose"
      158 is: class StepPayload:
      the quote is plimsoll/loop.py:163: COMMIT. There is no transcript field on purpose.

    AXES.md said SPEC.md:1331 for "the delegate never runs the verify"
      1331 is: ### What delegation does not cost, and why that is the whole point
      the quote is SPEC.md:1337: **P1 is untouched and matters more.** The harness runs every `verify` itself,

    Also: loop.py:669 is the def, the "never model-chosen" claim is loop.py:670; findings.py:77 is the class, its "A ruled-out finding without its obstruction is not a ledger entry" docstring is findings.py:78.

  The six pairs, all resolving:
    1 provenance stamp / read-only unstamped   REV nanobot.md:101 + nanobot.md:47   PL interpret.py:141 + SPEC.md:68
    2 unsigned agent commit identity            REV aider.md:33 + plandex.md:27      PL loop.py:670 + SPEC.md:994
    3 harness runs the verify itself            REV aider.md:37                      PL SPEC.md:1337 + receipts.py:174
    4 fresh session per step vs compaction      REV goose.md:33 + hermes-agent.md:45 PL loop.py:163 + loop.py:239
    5 frozen plan gated on a dead-end ledger    REV plandex.md:39                    PL plan.py:541 + plan.py:736
    6 ruled-out entries gate re-planning        REV autogen.md:71                    PL findings.py:78 + plan.py:724

  Review-side text confirming the contrast:
    aider.md:37  After edits: auto-lint (flake8 or user-configured per language) and auto-test. Failures "reflected" back to LLM for up to 3 self-correction rounds.
    aider.md:33  Auto-commits every LLM change with AI-generated conventional commit messages, tracks hashes for undo.
    plandex.md:27 ... assigning different models to **9 distinct roles**: planner, coder, architect, builder, whole-file-builder, summarizer, namer, commit-msg, exec-status.
    goose.md:33  Auto-compaction at 80% context threshold - summarizes via LLM and replaces visible messages.
    hermes-agent.md:45 Context compression still triggers at 50% of the window, now with a small-context floor so tiny models do not over-compact.
    nanobot.md:101 Genuinely novel - most frameworks treat memory as flat context or vector store, not living documents edited by the agent.
  ```

- obtained_by: python resolver over 43 candidate <abs-path>:<line> pairs printing each line back from the two read-only subject trees, then targeted grep -n over plimsoll/progress.py, plimsoll/loop.py, plimsoll/findings.py and SPEC.md for the distinctive quote substrings

### Axis established as a difference: plimsoll treats an unstamped file as human-authored and refuses to overwrite it, where the nanobot review records an agent making surgical edits to its own MEMORY.md, SOUL.md and USER.md with no authorship guard recorded

- evidence:

  ```
  Review side, at the pinned commit recorded for nanobot (82dec12f6641fac66172fbf9337a39a674629c6e):

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanobot.md:47
    **Dream** (heavyweight, two-phase): Phase 1 asks LLM to analyze unprocessed history against current files. Phase 2 delegates to `AgentRunner` with read/edit tools to make surgical edits to MEMORY.md, SOUL.md, USER.md. Scheduled via cron (default every 2 hours), advances separate `dream_cursor`, auto-commits via `GitStore` (dulwich-based).

  and the review names that posture as the project standout, which is the point - it is a deliberate design, not an oversight:

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanobot.md:101
    **Dream memory consolidation** is the standout. ... Genuinely novel - most frameworks treat memory as flat context or vector store, not living documents edited by the agent.

  plimsoll side, at c4616ea:

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/interpret.py:141
    class RefusingHumanOverwrite(InterpretError):
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/interpret.py:142
        """Target file exists without a valid stamp => human-authored => read-only."""

  /home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:63-64
    **Provenance is stamped, not guessed.** Every file the harness generates carries
    a marker in frontmatter. Unstamped means human-authored.
  /home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:68
    | human-authored (unstamped) | **read only** - never edit, never overwrite |
  /home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:71
    That rule is absolute and it is the reason the survey exists.

  The difference is the authorship test, not the file writing. Both projects write markdown the agent will later read. The nanobot review records no check on who wrote the target before editing it; plimsoll makes the absence of a stamp a refusal, enforced at the write path rather than by prompt.
  ```

- obtained_by: cat -n of reviews/general-purpose/nanobot.md lines 43-47 and 101 and of plimsoll/interpret.py:137-150 and SPEC.md:63-72, both trees read in place by absolute path

### Axis established as a difference: plimsoll derives the commit subject mechanically from the item id and pins a distinct unsigned harness identity, where the aider review records auto-commit of every LLM change with an AI-generated message and the plandex review records a dedicated commit-msg model role

- evidence:

  ```
  Review side, as recorded at each pinned commit:

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:33  (aider at f09d70659ae90a0d068c80c288cbb55f2d3c3755)
    Git integration is deep and central (`repo.py`). Auto-commits every LLM change with AI-generated conventional commit messages, tracks hashes for undo.

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:27  (plandex at e2d772072efadbe41d2946d97d79be55532dbab5)
    Sophisticated "model pack" system - curated presets (daily-driver, reasoning, strong, cheap, oss) assigning different models to **9 distinct roles**: planner, coder, architect, builder, whole-file-builder, summarizer, namer, commit-msg, exec-status.

  Both reviews record the commit message as model output. Neither review records a commit identity or signing policy at all.

  plimsoll side, at c4616ea:

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:670
        """The mechanical commit: subject cites the item id, never model-chosen.
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:674-675
        needs the commit to exist. Author and committer are pinned to the harness
        identity and signing is forced off, regardless of operator git config.
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:679
        message = f"{item_id}: {statement}"
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:682
        _git(root, "commit", "--allow-empty", "--no-gpg-sign", "-m", message, env=_COMMIT_ENV)

  with the reasoning stated as a claim about signatures rather than about style:

  /home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:987-990
    A signature asserts *"the holder of this key authored this"*. For an agent
    commit that assertion is **false** - the loop wrote it, not the person whose key
    would sign it. Signing agent output with a personal key is a systematic
    misattribution of exactly the claim signatures exist to make trustworthy.
  /home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:994
    | agent, per item, on its own branch | distinct (`plimsoll <noreply>`) | **no** |
  /home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:995
    | the human merge to `main` | the human | **yes** |

  Two distinct halves, and only the second is unopposed in the review set: a mechanically derived subject (aider and plandex both take the opposite route deliberately), and an explicit identity-and-signing policy (no review in the set records one either way, so this is established as a difference in what is addressed, not as a contest plimsoll wins).
  ```

- obtained_by: cat -n of reviews/coding/aider.md:33 and reviews/coding/plandex.md:27, then of plimsoll/loop.py:666-690 and SPEC.md:985-998, all read in place by absolute path

### Axis established as a difference: plimsoll runs every verify harness-side and gates the tick on a receipt bound to a tree SHA, where the aider review records test failure being reflected back into the model for self-correction rounds, leaving the agent as both actor and judge

- evidence:

  ```
  Review side, as recorded for aider at f09d70659ae90a0d068c80c288cbb55f2d3c3755:

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:37
    **Architect mode** (`architect_coder.py`): two-phase pattern where main model produces instructions, editor model applies edits. 14+ edit formats: diff, whole, unified diff, patch, fenced variants. After edits: auto-lint (flake8 or user-configured per language) and auto-test. Failures "reflected" back to LLM for up to 3 self-correction rounds.

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:21
    ... user input -> `InputOutput` -> `Coder.run_one()` -> ChatChunks prompt -> litellm -> parse edits -> apply to files -> lint/test -> auto-commit via `GitRepo`.

  The review records the test run as a stage inside the agent loop whose output is model input. Nothing in the recorded flow is an external gate on completion: the loop proceeds to auto-commit.

  plimsoll side, at c4616ea:

  /home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:1337-1339
    **P1 is untouched and matters more.** The harness runs every `verify` itself,
    outside the delegate, binding the result to a tree SHA with a negative control.
    The delegate report of success was never evidence and still is not.

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:174
    def check_gate(
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:177
        """SCHEMA.md section 1 gate over every ``verify_cmd`` the item owns."""
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:191
            return GateVerdict("missing", f"no receipt for `{command}`")
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:196-199
            return GateVerdict(
                "drop",
                f"assertion count fell {previous_count} -> {count} for"
                f" `{command}` - green over less ground is not green",
            )

  The difference being claimed is the locus of the check, not the existence of a test run. Both projects run tests. In the aider review the result is a prompt; in plimsoll it is a stored receipt the harness compares against the tree SHA, and four of check_gate verdicts are refusals a passing exit code cannot override.

  Caveat carried forward, and it is plimsoll own: SPEC.md:1342-1343 attributes the failure this design targets to `[Goose]` and `[OpenClaw]` on the strength of plimsoll own 2026-07-29 benchmark, not on anything either review records. That measurement must be cited as plimsoll own claim about upstream code it read directly, never as something the reviews recorded.
  ```

- obtained_by: cat -n of reviews/coding/aider.md lines 21 and 37, then of plimsoll SPEC.md:1331-1348 and plimsoll/receipts.py:174-200, all read in place by absolute path

### Axis established as a difference, with plimsoll own concession attached: plimsoll gives each step a closed payload with no transcript field, where the goose and hermes-agent reviews both record one long conversation compacted in place at a context threshold

- evidence:

  ```
  Review side, as recorded at each pinned commit:

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/goose.md:33  (goose at 3f5277538d5f6df1a88faca5e77cecc0ee208ae1)
    SQLite via sqlx (schema v10) with full conversation history ... Auto-compaction at 80% context threshold - summarizes via LLM and replaces visible messages.

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:45  (hermes-agent at 7b5ba2054721dde998ed47fd4a0f031955278e99)
    Context compression still triggers at 50% of the window, now with a small-context floor so tiny models do not over-compact.

  Two more instances in the same direction, so this is the norm rather than two outliers:
  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/codex-cli.md:31
    Context compaction uses a summarization prompt to shrink context when it grows large, with both inline and remote modes and a 20k token max per compacted message.
  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanobot.md:45
    **Consolidator** (lightweight): token-budget-triggered summarization. When session exceeds `context_window_tokens - max_completion_tokens - 1024`, picks a user-turn boundary, archives evicted messages via LLM summary call ...

  plimsoll side, at c4616ea:

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:159
        """Everything a step session will ever see, as data.
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:163
        COMMIT. There is no transcript field on purpose.
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:240
        """The one payload constructor - a step cannot receive what this omits."""

  The difference is what carries between steps. The reviews record a growing message list that is summarized when it gets too big; plimsoll records a fixed-shape payload of pinned context plus a single `carry` string, so the question of what to drop never arises for the step boundary.

  THE CONCESSION, which must travel with this axis or it overclaims. plimsoll own source says per-step freshness does not hold on the delegate path:

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/executor.py:145-150
        Session scoping - why the seam carries ``item_id``: the steps of one
        attempt share one delegate session (the first step ``session_id`` is
        captured; later steps of the same item pass ``--resume``), and PREPARE
        always starts fresh, so a new item - or a retry, whose worktree was just
        reset to the last commit - never resumes a stale session. Per-*step*
        freshness is conceded (section 16); per-item freshness survives.

  So the honest form of the axis is per-item freshness, not per-step, on the executor path plimsoll actually ships.
  ```

- obtained_by: cat -n of reviews/coding/goose.md:33, reviews/general-purpose/hermes-agent.md:45, reviews/coding/codex-cli.md:31 and reviews/general-purpose/nanobot.md:45, then of plimsoll/loop.py:156-175, loop.py:239-243 and plimsoll/executor.py:140-150, all read in place by absolute path

### Axis established as a difference: plimsoll freezes the checklist one-way after validation and gates any later growth on a dead-end ledger that refuses a statement verbatim-matching a ruled-out claim, where the plandex review records a two-stage plan with no freeze and the autogen review records re-planning as the design

- evidence:

  ```
  Review side, as recorded at each pinned commit:

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:39  (plandex at e2d772072efadbe41d2946d97d79be55532dbab5)
    The defining "plan" concept. Two stages: **Planning** (context selection + task breakdown) and **Implementation** (code per subtask). Architect model analyzes codebase map, planner breaks into numbered subtasks, coder implements each. Builds queued per-file and executed in parallel.

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/autogen.md:71  (autogen at 027ecf0a379bcc1d09956d46d12d44a3ad9cee14)
    **Magentic-One orchestrator** (arXiv:2411.04468, Fourney et al. 2024) introduced progress-ledger-based planning with stall detection and **re-planning**, benchmark-winning at publication time.

  The plandex passage records a plan produced then implemented, with no freeze step recorded; the autogen passage records revising the plan mid-run as the published contribution. Those are the two shapes plimsoll rejects.

  plimsoll side, at c4616ea:

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:541-543
    def freeze_checklist(conn: sqlite3.Connection, run_id: str) -> None:
        """Set ``frozen=1`` on all of the run items (0->1 is the allowed direction)."""
        conn.execute("UPDATE item SET frozen = 1 WHERE run_id = ?", (run_id,))

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:558
          "not done. The checklist will be frozen: plan the whole run now.\n\n"

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:724-725
    def ruled_out_ledger(conn: sqlite3.Connection, run_id: str) -> tuple[str, ...]:
        """The dead-end ledger: every ruled-out claim, in recorded order."""

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:747
        """Add items to an open run frontier; the ledger is read first.
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:758-759
        - a statement verbatim-matches a ruled-out claim (``RuledOutStatement`` -
          SCHEMA.md section 1 dead-end ledger, read before the frontier grows);

  Two things are being claimed and they are separable. The freeze is the weaker half: plimsoll own SPEC.md section 13 Q6 already records that nothing in the review set freezes, so it rests on absence across 23 reviews rather than on a recorded contrast. The dead-end ledger is the stronger half, because the autogen review records the nearest thing in the set - a progress ledger driving re-planning - and that ledger tracks steps completed, not claims closed off, so it cannot refuse a restatement of a dead end.

  Not claimed: that freezing is better. The plandex and autogen designs solve a different problem (adapting to what implementation reveals) and plimsoll pays for the freeze with the failure recorded at LATER.md:202, a frozen verify that is wrong having no correction path.
  ```

- obtained_by: cat -n of reviews/coding/plandex.md:39 and reviews/frameworks/autogen.md:71, then of plimsoll/plan.py:541-560 and plan.py:724-770, all read in place by absolute path

### Axis established as a difference in the narrow form only: a ruled-out result is a first-class ledger entry that must carry its obstruction and is read back to refuse re-planning, where the autogen review records a progress ledger that tracks steps completed and drives re-planning but records nothing that closes ground off

- evidence:

  ```
  Review side, as recorded for autogen at 027ecf0a379bcc1d09956d46d12d44a3ad9cee14 - and this passage is the reason the axis is narrow rather than broad:

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/autogen.md:71
    **Magentic-One orchestrator** (arXiv:2411.04468, Fourney et al. 2024) introduced progress-ledger-based planning with stall detection and re-planning, benchmark-winning at publication time.

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/microsoft-agent-framework.md:37  (carried into the successor framework)
    ... `MagenticBuilder` (Magentic-One orchestrator with progress ledger and plan review).

  So "a ledger" is prior art and is NOT claimed here. What the reviews record is a ledger of task progress, consulted to decide the next step. What they do not record is a durable record of what has been ruled out, or any refusal keyed to it.

  plimsoll side, at c4616ea:

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/findings.py:77-78
    class MissingObstruction(FindingError):
        """A ruled-out finding without its obstruction is not a ledger entry."""

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/findings.py:93-94
    class AlreadySuperseded(FindingError):
        """Two heirs to one finding is an ambiguity, not a correction."""

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/findings.py:127
        Returns the mechanical finding id. Validation happens before any side

  and the ledger is fed back into planning, which is the half that has no counterpart in the reviews:

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:725
        """The dead-end ledger: every ruled-out claim, in recorded order."""
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:758-759
        - a statement verbatim-matches a ruled-out claim (``RuledOutStatement`` -
          SCHEMA.md section 1 dead-end ledger, read before the frontier grows);

  A second, separable strand on the same axis, offered as reporting rather than planning:

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/progress.py:347-348
        # No done/total, no percentage, no estimate anywhere in this rendering:
        # the denominator is invented by the thing being measured (SPEC section 7).

  The claim stands as: negative results are typed, mandatory in their obstruction field, and consulted before the frontier grows. It does not stand as: plimsoll invented the ledger. The autogen review is cited in the section itself so the concession is visible rather than implied.
  ```

- obtained_by: cat -n of reviews/frameworks/autogen.md:71 and reviews/frameworks/microsoft-agent-framework.md:37, then of plimsoll/findings.py:65-140, plan.py:724-770 and progress.py:344-352, all read in place by absolute path

### The FINDINGS.md wipe problem is solved in practice: LEDGER-ROWS.md holds the canonical rows and scripts/append_ledger_rows.py replays them idempotently after each plimsoll finding call, so verify v_fd83487ad10d passes with 6 established-difference rows all resolving

- evidence:

  ```
  The mechanism, demonstrated. Each plimsoll finding call regenerated FINDINGS.md and destroyed the rows appended before it; the replay put back every row, and the append counter shows the wipe happening and being repaired each time:

    appended 1 row(s); ledger now carries 1
    appended 2 row(s); ledger now carries 2
    appended 3 row(s); ledger now carries 3
    appended 4 row(s); ledger now carries 4
    appended 5 row(s); ledger now carries 5
    appended 6 row(s); ledger now carries 6

  Item verify, run verbatim:
    $ established-difference rows 6
    exit=0

  Six axes established, each recorded to the ledger at the moment it was settled (f_78d5cce7ff50, f_402e96306e8d, f_15f1469145d3, f_e24d6f0719ff, f_3983b905805c, f_9da4c053095b), one row above the floor of 5.

  Subject trees unchanged after all six axes were read:
    $ sha256sum -c --quiet MANIFEST.sha256 && echo "manifest ok"
    manifest ok
    $ git -C ...-plimsoll rev-parse HEAD
    c4616ea6c7fad38e7082ef41bbf47cdf1b7f78c5
    plimsoll clean
    reviews clean

  The no-copies acceptance check still reports exactly one file, .plimsoll/run.lock, which is the known empty-file hash collision against the two .gitkeep entries and not a copy.

  Two axes moved off their AXES.md hypothesis while being settled, and both moves are in the file:
    - axis 4 (fresh session per step) had to be narrowed to per-ITEM freshness, because plimsoll executor.py:145-150 concedes per-step freshness on the delegate path it actually ships;
    - axis 6 (findings ledger) had to be narrowed to the dead-end record and the obstruction requirement, because autogen.md:71 records a progress ledger.
  Neither narrowing was discovered by the verify; both came from reading the passage rather than the heading.
  ```

- obtained_by: Ran scripts/append_ledger_rows.py after each of six plimsoll finding calls, then the item verify v_fd83487ad10d verbatim, then sha256sum -c against MANIFEST.sha256, git rev-parse and git status --porcelain on both subject trees, and the SPEC.md no-copies acceptance script

### The frozen ledger rows do not have to be batched until the end of the run: LEDGER-ROWS.md as the canonical copy plus an idempotent replay script run after every plimsoll finding call keeps FINDINGS.md conforming continuously, which is what the item actually asked for

- evidence:

  ```
  This corrects the operational half of f_442ff663aa00. Its claim stands unchanged - plimsoll/findings.py:320 regenerates FINDINGS.md whole from the DB, so a hand-appended row is destroyed by the next recording. What was wrong was the conclusion drawn from it, that the rows must therefore go in once after the final finding call of the whole run.

  The working route, demonstrated across six axes in item i_8272c3f25f94:

    1. establish the axis
    2. plimsoll finding --established        (this wipes any rows already appended)
    3. capture date -u +%Y-%m-%dT%H:%M:%SZ into LEDGER-ROWS.md with the row
    4. scripts/append_ledger_rows.py         (replays ALL accumulated rows, skipping any already present)

  The counter shows the wipe and the repair on every cycle:
    appended 1 row(s); ledger now carries 1
    appended 2 row(s); ledger now carries 2
    appended 3 row(s); ledger now carries 3
    appended 4 row(s); ledger now carries 4
    appended 5 row(s); ledger now carries 5
    appended 6 row(s); ledger now carries 6
    appended 6 row(s); ledger now carries 6   <- after a seventh finding call

  Why this matters beyond tidiness: the batch-at-the-end route made FINDINGS.md non-conforming for the entire middle of the run, so verify v_fd83487ad10d and the SPEC acceptance ledger check would both have failed at every point until the last write. The replay route means the ledger is correct after every single recording, and the timestamps are the real ones captured when each axis was settled rather than reconstructed afterwards.

  Two constraints that survive from f_442ff663aa00 and must be carried into items 5, 6 and 9:
    - the replay must run after EVERY plimsoll finding call, including the last one of each item, or the rows vanish;
    - COMPARISON.md must still be written or touched after the final FINDINGS.md mutation, because item 9 checks that the ledger is not newer than COMPARISON.md.

  Verified after the seventh call:
    $ established-difference rows 6
    exit=0
  ```

- obtained_by: Ran the four-step cycle six times in item i_8272c3f25f94, then ran verify v_fd83487ad10d verbatim after a further plimsoll finding call and re-replay
- supersedes: f_442ff663aa00

### Eight ruled-out citation pairs are machine-resolved and ready for FINDINGS.md rows, against a floor of five, and every review passage was checked to contain the mechanism rather than merely a heading near it

- evidence:

  ```
  All eight pairs printed back verbatim from the two read-only subject trees:

  1 item state machine, claim expiry, retry history  [hermes-agent]
    REV reviews/general-purpose/hermes-agent.md:47 "Tasks flow `triage -> todo -> scheduled -> ready -> running -> blocked -> review -> done`; ... `task_runs` give retry history with heartbeats and PIDs; crash recovery uses claim-expiry reclaim plus a `failure_limit` auto-block."
    PL  plimsoll/queue.py:53  _ALLOWED: frozenset[tuple[str, str]] = frozenset(

  2 autonomy as independent flags in named presets  [plandex]
    REV data/agents/plandex.yml:34  "- Five autonomy presets (full/semi/plus/basic/none/custom)"
    PL  plimsoll/presets.py:52  """One named autonomy bundle - five independent booleans, nothing else."""

  3 checkpoint, resume and rewind  [cline]
    REV reviews/coding/cline.md:33 "**Checkpoint system** uses shadow Git repos to snapshot workspace at each step - diff, compare, restore."
    PL  plimsoll/lifecycle.py:402  def resume(

  4 typed and structured validation at the seams  [pydantic-ai]
    REV reviews/frameworks/pydantic-ai.md:71 "**Generic typing of agents** (`Agent[DepsT, OutputT]`) ... lifts agent dependency types and output types into the type system"
    PL  plimsoll/turn.py:35  class ContextOverflow(Exception):

  5 secrets structurally unreachable, .env shadow-mounted to /dev/null  [nanoclaw]
    REV reviews/general-purpose/nanoclaw.md:103 "`.env` shadow-mounted to `/dev/null` to prevent credential leakage."
    PL  plimsoll/safety.py:104  def sandboxed_argv(command: str, root: str | Path) -> list[str]:

  6 declarative success checks gating task completion  [goose]
    REV reviews/coding/goose.md:37 "Recipes provide declarative task config with parameters, extensions, success checks."
    PL  plimsoll/receipts.py:174  def check_gate(

  7 enforced iteration and cost budgets  [swe-agent]
    REV reviews/coding/swe-agent.md:25 "Cost tracking thorough: per-instance limits, total limits, call limits, thread-safe global stats."
    PL  plimsoll/bounds.py:238  def item_ceiling(conn: sqlite3.Connection, run_id: str) -> ItemCeiling:

  8 detached heartbeat and scheduled service  [nanobot]
    REV reviews/general-purpose/nanobot.md:55 "`HeartbeatService` (`heartbeat/service.py`) provides periodic wake-ups ... `CronService` ... manages persistent jobs"
    PL  plimsoll/detached.py:201  def heartbeat_status(

  all 8 pairs resolve

  Three of the eight are conceded in plimsoll own source rather than only inferred: presets.py:3 credits ``[Plandex]``, SPEC.md:945 credits ``[NanoClaw]`` for the .env shadow mount, and SPEC.md:1206 heads "Receipt-gated completion is not novel - two prior implementations". Two are only partly ruled out and must be written as such: the sandbox rule-out is on the mechanism, not the default, and the budget rule-out leaves plimsoll unbuilt run ceiling (LATER.md:176) on the other side.
  ```

- obtained_by: python resolver over 21 candidate <abs-path>:<line> pairs printing each line back untruncated from the two read-only subject trees, both read in place by absolute path; plus grep -rn over the reviews tree for the distinctive mechanism substrings

### The axis ledger now carries 14 rows, 6 established-difference and 8 ruled-out, so the COMPARISON.md floors for both of those columns are met with margin; the remaining unmet floor is the 3 plimsoll-gap rows, none of which is written yet

- evidence:

  ```
  $ frozen verify v_973a48e766e1
  ruled-out rows 8
  total ledger rows 14
  total citations across ruled-out rows 31

  The eight ruled-out axes and the agent that already does each:
    1 item state machine, claim expiry, retry history        hermes-agent
    2 secrets structurally unreachable, .env to /dev/null     nanoclaw   (mechanism only)
    3 autonomy as independent flags in named presets          plandex
    4 declarative success checks gating completion            goose      (general form only)
    5 checkpointing, resume and rewind                        cline
    6 typed and structured validation at the seams            pydantic-ai
    7 enforced iteration and cost budgets                     swe-agent  (enforcement half only)
    8 detached heartbeat and scheduled service                nanobot

  Distinct agents named across the eight: hermes-agent, nanoclaw, plandex, goose, cline, pydantic-ai, swe-agent, nanobot, plus microsoft-agent-framework and langgraph as secondary instances. That is 10 of the 23.

  Three of the eight are partial and each row says so on its face rather than in a footnote: the sandbox rule-out is on the mechanism and not the default, the receipt rule-out is on the general form and not the tree-bound receipt or negative control, and the budget rule-out leaves the plimsoll run ceiling unbuilt at LATER.md:176. Two of the eight run against plimsoll rather than for it: cline checkpointing is finer-grained than anything plimsoll ships, and pydantic-ai static typing is stronger than the plimsoll exception taxonomy.

  Both subject trees are unchanged after this item:
  $ sha256sum -c --quiet MANIFEST.sha256 && echo "manifest ok"
  manifest ok
  $ git -C <plimsoll> status --porcelain | wc -l
  0
  $ git -C <reviews> status --porcelain | wc -l
  0

  What the next item inherits: the gap column is empty. AXES.md carries four gap candidates (memory store, provider breadth, MCP extension ecosystem, structural repo map) and the memory one is the only one already confirmed against the tree rather than taken on the word of LATER.md.
  ```

- obtained_by: Ran the frozen verify v_973a48e766e1 against FINDINGS.md after replaying LEDGER-ROWS.md, then sha256sum -c against MANIFEST.sha256 and git status --porcelain on both read-only subject trees

### The ruled-out column closes at 9 rows covering 11 distinct reviewed agents, and the stall-detection result recorded during the previous item had no ledger row until now, which is a failure mode the row format invites: a finding and its row are separate artefacts and only the row reaches COMPARISON.md

- evidence:

  ```
  $ frozen verify v_973a48e766e1, after adding the ninth row
  ruled-out rows 9
  total rows 15

  The gap that was caught: f_f9b6889988b9 recorded stall detection as ruled out against autogen.md:71 while item i_8272c3f25f94 was settling the established-difference axes. That finding was in FINDINGS.md, but no `- <ts> | ruled-out | ...` row existed for it, so an artefact built by reading the frozen rows alone would have silently dropped it and item #9 could have re-derived the same ground as a difference. The row is now written and cites autogen.md:71 with plimsoll/stall.py:55.

  The nine ruled-out axes and the agent that already does each:
    1 item state machine, claim expiry, retry history        hermes-agent
    2 secrets structurally unreachable, .env to /dev/null     nanoclaw    (mechanism only)
    3 autonomy as independent flags in named presets          plandex
    4 declarative success checks gating completion            goose       (general form only)
    5 checkpointing, resume and rewind                        cline
    6 typed and structured validation at the seams            pydantic-ai
    7 enforced iteration and cost budgets                     swe-agent   (enforcement half only)
    8 detached heartbeat and scheduled service                nanobot
    9 stall detection on open-ended work                      autogen

  Distinct agents named across the nine, counting secondary instances: hermes-agent, nanoclaw, plandex, goose, cline, pydantic-ai, swe-agent, nanobot, autogen, microsoft-agent-framework, langgraph. That is 11 of 23.

  Integrity at close:
  $ sha256sum -c --quiet MANIFEST.sha256 && echo "manifest ok"
  manifest ok
  $ git -C <plimsoll> rev-parse --short HEAD
  c4616ea
  $ git -C <plimsoll> status --porcelain | wc -l
  0
  $ git -C <reviews> status --porcelain | wc -l
  0

  The general lesson for the remaining items: after every plimsoll finding call that settles an axis, write the row too. The replay script keeps FINDINGS.md conforming, but nothing checks that every axis-settling finding has a corresponding row, and the verify counts rows, not findings.
  ```

- obtained_by: Cross-read the ### headings of FINDINGS.md against the frozen ledger rows to find settled axes with no row, then added the missing row via LEDGER-ROWS.md and scripts/append_ledger_rows.py and re-ran the frozen verify v_973a48e766e1 plus sha256sum -c and git status on both read-only subject trees

### Five plimsoll-gap axes are citation-ready with every line printed back from the pinned trees, and each absence is confirmed against the tree rather than taken on LATER.md word; but LATER.md:180 overstates its own gap, because watcher.py:167 does alert on stall.detected while progress.py has zero references to stalls

- evidence:

  ```
  Absences confirmed by grep over the plimsoll tree at c4616ea (hit counts; zero means absent):
    $ grep -rin "mcp\b" --include=*.py plimsoll/ | wc -l          -> 0
    $ grep -rin "tree.sitter|repo.map|pagerank|ctags" ... | wc -l -> 0
    $ grep -in "stall" plimsoll/progress.py | wc -l               -> 0
    $ ls plimsoll/                                                -> 34 modules, no memory.py

  Citation pairs, each line printed back from the file (path:line: content):

  G1 memory store and invalidation
    LATER.md:46: ## Memory invalidation is not built (SPEC.md 6) - the largest known gap
    LATER.md:48: There is no `plimsoll/memory.py`. The durable/volatile split, the probe
    reviews/general-purpose/hermes-agent.md:41: **Built-in memory**: `MEMORY.md` + `USER.md` ... **Pluggable providers** ... 8 providers
    reviews/frameworks/memu.md:3: > A memory framework for 24/7 proactive agents - hierarchical storage with "memory as file system" paradigm
    reviews/frameworks/crewai.md:33: Unified memory architecture in `memory/unified_memory.py` (1,062 lines)

  G2 provider and model breadth
    plimsoll/executor.py:165:     model: str = "opus"
    reviews/coding/cline.md:3: > ... 46 LLM providers, checkpoint system via shadow Git repos, MCP tool extensibility
    reviews/general-purpose/nullclaw.md:3: > ... a static Zig binary (678KB) that boots in <2ms with 50+ providers, 19 channels
    reviews/coding/goose.md:25: 25+ providers: Anthropic, OpenAI, Google, Azure, Bedrock, Vertex AI, Ollama ...

  G3 tool extension over an open protocol
    plimsoll/loop.py:271: STEP_TOOLS: dict[str, tuple[dict[str, Any], ...]] = {
    reviews/coding/goose.md:71: **MCP-first extension architecture** - 70+ extensions via open protocol, ahead of market.
    reviews/frameworks/gbrain.md:3: > A personal "second brain" ... exposed via MCP server and CLI.

  G4 structural code context / repo map
    plimsoll/loop.py:163:         COMMIT. There is no transcript field on purpose.
    reviews/coding/aider.md:71: **Repo map** using tree-sitter + PageRank is genuinely innovative
    reviews/coding/plandex.md:35: Multi-layered. Each plan has its own git repository on server filesystem

  G5 stalls never reach the progress view
    LATER.md:180: - **D4: a stalled window never reaches `progress`.** `stall.detected` is
    LATER.md:181:   emitted, and `progress.py` contains no reference to stalls, so the
    LATER.md:182:   operator window on a stalled run is identical to its window on a healthy one
    reviews/frameworks/microsoft-agent-framework.md:41: **DevUI** ... OpenTelemetry trace viewer

  THE D4 OVERSTATEMENT. The narrow half of LATER.md:180 holds: progress.py has zero
  stall references. The broad half at LATER.md:182 does not, because the watcher
  surfaces the event:

    plimsoll/watcher.py:167:             elif etype == "stall.detected":
    plimsoll/watcher.py:169:                     alerts.append(_alert("STALL", rid, event["item_id"], "stall detected", data))

  So the operator window on a stalled run is NOT identical to a healthy one when the
  watcher is running. The G5 row must claim the narrow gap (the progress rendering is
  stall-blind) and not repeat LATER.md broad sentence. This is the second LATER.md
  entry found overstated at c4616ea, after f_ad7c435ee960 on the delegate model pin.

  DOUBLE-COUNTING TO AVOID. LATER.md:176 (D1, run ceiling never set) is already spent
  in the ruled-out row at 2026-08-01T14:51:00Z, and workspace checkpoint/resume is
  spent in the ruled-out row at 2026-08-01T14:50:16Z, so LATER.md:80 (the preamble is
  not resumable) is held back as a sixth candidate rather than used.
  ```

- obtained_by: grep -rin over plimsoll/*.py for mcp, tree-sitter/repo-map and stall terms; ls plimsoll/; sed of LATER.md:40-60, LATER.md:170-190, LATER.md:80-90, plimsoll/watcher.py:160-175, plimsoll/executor.py:155-172 and plimsoll/loop.py:265-285; then a python script opening each candidate review and plimsoll file by absolute path and printing the cited 1-based line back verbatim. Both subject trees read in place, nothing written outside the run root.

### plimsoll-gap axis 1 of 4: plimsoll ships no persistent memory store and no invalidation of what a memory holds, which its own LATER.md:46 calls the largest known gap, against reviewed agents whose reviews record memory as a subsystem or as the entire product

- evidence:

  ```
  PLIMSOLL SIDE - absent, confirmed against the tree at c4616ea rather than taken on LATER.md word:

    $ ls /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/ | wc -l
    34          # no memory.py among them

    /home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:46
    ## Memory invalidation is not built (SPEC.md 6) - the largest known gap

    LATER.md:48-50
    There is no `plimsoll/memory.py`. The durable/volatile split, the probe
    command carried by every volatile entry, and the re-probe at the first step of
    every run are all specified in 6 and absent from 1a and 1b.

    LATER.md:52-57 gives the failure this gap admits, in plimsoll own words:
    the node probed for Docker, found none, wrote *"Do not re-derive this each
    iteration, and do not try to install Docker"* into its own memory, and
    believed itself for eleven hours after Docker was installed.

  REVIEW SIDE - what these reviews recorded at their pinned commits:

    reviews/general-purpose/hermes-agent.md:41 (pinned 7b5ba205, 2026-07-12)
    The three-layer model is intact. **Session DB**: `hermes_state.py` (SQLite +
    FTS5, WAL). **Built-in memory**: `MEMORY.md` + `USER.md` ... loaded at session
    start, fenced in `<memory-context>` tags, and treated as authoritative across
    compaction. **Pluggable providers**: `agent/memory_manager.py` now enforces a
    single external provider ... `plugins/memory/` has grown to **8 providers**

    reviews/frameworks/memu.md:3 (pinned 357aefc8, 2026-03-23)
    > A memory framework for 24/7 proactive agents - hierarchical storage with
    "memory as file system" paradigm, multi-modal ingestion, and tiered retrieval.

    reviews/frameworks/crewai.md:33 (pinned 5b6f89fe, 2026-04-15)
    Unified memory architecture in `memory/unified_memory.py` (1,062 lines) ...
    Retrieval uses composite scoring: recency (30% default, with 30-day half-life),
    semantic similarity (50%), and importance (20%) ... Consolidation auto-merges
    similar memories above a threshold.

  THE ASYMMETRY IS NOT TOTAL. crewai.md:33 records recency decay with a 30-day
  half-life and consolidation-by-similarity, which is staleness handling by age and
  by redundancy. Neither is the probe-per-entry re-derivation SPEC.md 6 specifies,
  so the reviews record richer storage than plimsoll has, and none of the three
  records the specific invalidation mechanism plimsoll specified and did not build.
  plimsoll is behind on both halves: it has neither the store nor the invalidation.

  Ledger row appended to LEDGER-ROWS.md and replayed onto FINDINGS.md.
  ```

- obtained_by: ls of the plimsoll module directory and sed of LATER.md:40-60 on the read-only plimsoll tree at c4616ea; python script printing reviews/general-purpose/hermes-agent.md:41, reviews/frameworks/memu.md:3 and reviews/frameworks/crewai.md:33 back verbatim from the reviews tree at 7066c2e; pinned commits from INVENTORY.md. Both trees read in place by absolute path.

### plimsoll-gap axis 2 of 4: plimsoll runs one provider route with the model pinned to a single alias and no registry, against reviews recording 46, 50+ and 25+ providers; the gap is deliberate and stated as the cost of a subscription constraint, but it is still the narrower capability

- evidence:

  ```
  PLIMSOLL SIDE - one route, one pinned alias:

    /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/executor.py:160-165
        # Passed as ``--model``. Without it the delegate silently inherits whatever
        # the CLI is configured to (haiku on the box this was built on), so a run
        # model was neither chosen nor recorded. An alias rather than a pinned id:
        # the CLI resolves it against whatever the subscription actually grants.
        model: str = "opus"

    The whole backend surface, by grep for class definitions:
    $ grep -n "class .*Backend" plimsoll/*.py
    plimsoll/delegate_backend.py:99:class DelegateBackend:
    plimsoll/live_backend.py:163:class LiveBackend:
    plimsoll/faux_backend.py:109:class FauxBackend:
    plimsoll/turn.py:84:class Backend(Protocol):

    One Protocol, one live route, one delegate route that shells out to `claude -p`,
    one faux backend for tests. There is no provider registry and no model catalogue.

  REVIEW SIDE - what these reviews recorded at their pinned commits:

    reviews/coding/cline.md:3 (pinned a0faf7c6, 2026-04-10)
    > The most comprehensive open-source VS Code coding agent - 46 LLM providers,
    checkpoint system via shadow Git repos, MCP tool extensibility, and
    human-in-the-loop approval at every step.

    reviews/general-purpose/nullclaw.md:3 (pinned d55073a5, 2026-04-05)
    > The smallest fully autonomous AI assistant infrastructure - a static Zig
    binary (678KB) that boots in <2ms with 50+ providers, 19 channels, and
    multi-layer sandboxing.

    reviews/coding/goose.md:25 (pinned 3f527753, 2026-04-11)
    25+ providers: Anthropic, OpenAI, Google, Azure, Bedrock, Vertex AI, Ollama,
    OpenRouter, Databricks, GitHub Copilot, LiteLLM, Snowflake, Venice, xAI,
    NanoGPT, Tetrate, SageMaker TGI, plus ACP-based ... Each implements `Provider`
    trait with streaming. Canonical model registry normalizes names/capabilities
    across providers. Local inference via llama.cpp and Hugging Face Candle.

    nullclaw is the sharpest instance because it is the smallest project in the set:
    a 678KB binary carries 50+ providers, so provider breadth is not a thing only
    large projects can afford, and plimsoll cannot attribute its single route to size.

  WHY IT IS A GAP AND NOT MERELY A CHOICE. plimsoll SPEC.md:1288 states the
  subscription constraint the single route serves, and executor.py:162-164 records
  that pinning the alias fixed a real defect. Both are reasons; neither makes the
  capability equal. A run that must use a provider plimsoll does not route to has no
  path, and goose canonical model registry is a capability plimsoll has no analogue
  for at any size.
  ```

- obtained_by: sed of plimsoll/executor.py:155-172 and grep -n "class .*Backend" plimsoll/*.py on the read-only plimsoll tree at c4616ea; python script printing reviews/coding/cline.md:3, reviews/general-purpose/nullclaw.md:3 and reviews/coding/goose.md:25 back verbatim from the reviews tree at 7066c2e; pinned commits from INVENTORY.md.

### plimsoll-gap axis 3 of 4: plimsoll has no tool-extension mechanism of any kind, with zero MCP references across its 34 modules and a hardcoded three-entry tool table, against reviews recording 70+ extensions over an open protocol and a whole product exposed as an MCP server

- evidence:

  ```
  PLIMSOLL SIDE - a closed, hardcoded tool table and no extension path:

    $ grep -rin "mcp\b" --include=*.py /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/ | wc -l
    0

    /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:268-275
    # COMMIT gets no tools at all: the harness makes the git commit mechanically,
    # and a session that can still mutate the worktree after verify passed would
    # invalidate the verify it is reporting on.
    STEP_TOOLS: dict[str, tuple[dict[str, Any], ...]] = {
        "PREPARE": (READ_FILE_TOOL,),
        "EXECUTE": (READ_FILE_TOOL, WRITE_FILE_TOOL),
        "COMMIT": (),
    }

    Two tools total, granted per step from a module-level dict. There is no registry,
    no plugin directory, no config key and no protocol client: an operator who wants
    a third tool edits this dict and ships a new version of plimsoll.

  REVIEW SIDE - what these reviews recorded at their pinned commits:

    reviews/coding/goose.md:71 (pinned 3f527753, 2026-04-11)
    **MCP-first extension architecture** - 70+ extensions via open protocol, ahead
    of market. **Multi-layer security pipeline** ... **Tool shim** for
    non-tool-capable models ... **ACP** for inter-agent communication.

    reviews/frameworks/gbrain.md:3 (pinned 27eb87f1, 2026-04-10)
    > A personal "second brain" that indexes markdown files into Postgres +
    pgvector for hybrid semantic search, exposed via MCP server and CLI.

    reviews/coding/cline.md:3 records "MCP tool extensibility" as one of four
    headline properties, so this is not a single-agent property either.

    gbrain is the instance that shows the protocol cuts both ways: goose is an MCP
    *client* with 70+ extensions, gbrain is an MCP *server* others consume. plimsoll
    is neither, so it can neither gain a capability from the ecosystem nor offer one
    to it.

  WHAT THE AXIS MUST NOT OVERCLAIM. The comment at loop.py:268 gives a real reason
  for the COMMIT row specifically: a session that can still write after verify passed
  would invalidate the receipt it reports on. That argues for withholding write tools
  at COMMIT. It does not argue for having no extension mechanism at PREPARE or EXECUTE,
  which is the actual gap, and plimsoll records no reason for that anywhere in the
  tree. This is a gap by omission, not a documented trade like the provider one.
  ```

- obtained_by: grep -rin for mcp over plimsoll/*.py returning 0 hits, and sed of plimsoll/loop.py:265-285 on the read-only plimsoll tree at c4616ea; python script printing reviews/coding/goose.md:71, reviews/frameworks/gbrain.md:3 and reviews/coding/cline.md:3 back verbatim from the reviews tree at 7066c2e.

### plimsoll-gap axis 4 of 4: plimsoll nothing indexes the repository, with zero tree-sitter, repo-map, PageRank or ctags references across its 34 modules, so a step gets a worktree and a free-text carry string where the aider and plandex reviews record a structural map that selects what the model sees

- evidence:

  ```
  PLIMSOLL SIDE - no index, confirmed by grep over the tree at c4616ea:

    $ grep -rin "tree.sitter|repo.map|pagerank|ctags" --include=*.py plimsoll/ | wc -l
    0

    What a step gets instead, in full:

    /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:156-167
    @dataclass(frozen=True)
    class StepPayload:
        """Everything a step session will ever see, as data.

        ``carry`` is the one step-specific field: repo orientation for PREPARE,
        PREPARE returned note for EXECUTE, diff stat + verify outcome for
        COMMIT. There is no transcript field on purpose.
        """

        step: str
        pinned: PinnedContext
        carry: str

    Three fields. "Repo orientation for PREPARE" is prose in a string, produced by
    whatever wrote the carry; nothing computes it from the repository structure.

  REVIEW SIDE - what these reviews recorded at their pinned commits:

    reviews/coding/aider.md:71 (pinned f09d7065, 2026-04-08)
    **Repo map** using tree-sitter + PageRank is genuinely innovative - selects
    most contextually relevant symbols for the prompt.

    reviews/coding/plandex.md:35 (pinned e2d77207, 2025-10-03)
    Multi-layered. Each plan has its own git repository on server filesystem ...
    Tree-sitter project map for structural awareness. "Rewind" lets users step
    back through history with optional auto-revert.

  TWO HONEST QUALIFICATIONS, both of which narrow the gap without closing it.

  First, plandex is the stalest snapshot in the corpus at 2025-10-03, ~10 months
  before this comparison, so it is the weakest of the two citations. aider at
  2026-04-08 carries the axis.

  Second, the closed payload is a deliberate design and the same mechanism produces
  an established-difference row elsewhere (fresh session per step, 2026-08-01T14:40:37Z).
  That row and this one are the two sides of one choice: a payload a step cannot
  exceed is also a payload that cannot include a computed view of the repository.
  The gap is real regardless - plimsoll hands the delegate a worktree and no map,
  and on a large repository the delegate must find its own way in with read_file.
  ```

- obtained_by: grep -rin for tree-sitter, repo-map, pagerank and ctags over plimsoll/*.py returning 0 hits, and sed of plimsoll/loop.py:156-172 on the read-only plimsoll tree at c4616ea; python script printing reviews/coding/aider.md:71 and reviews/coding/plandex.md:35 back verbatim from the reviews tree at 7066c2e; pinned commit dates from the identity.commit_date fields recorded in INVENTORY.md.

### plimsoll-gap axis 5: the stall signal never reaches the progress rendering, with zero stall references in progress.py, but plimsoll own LATER.md:182 overstates this gap by claiming the operator window on a stalled run is identical to a healthy one, which watcher.py:167 falsifies at c4616ea

- evidence:

  ```
  THE GAP, in the narrow form that holds:

    $ grep -in "stall" /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/progress.py | wc -l
    0

    /home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:180-185
    - **D4: a stalled window never reaches `progress`.** `stall.detected` is
      emitted, and `progress.py` contains no reference to stalls, so the
      operator window on a stalled run is identical to its window on a healthy
      one. SPEC.md 5 says that on a subscription backend, where the ceiling is
      not in dollars, "stall detection becomes the primary signal, not the
      ceiling".

    This matters more than it looks: LATER.md:189 records that the per-item dollar
    cap was removed on 2026-07-30 on the explicit grounds that stall detection
    covers the runaway case, and LATER.md:190 concedes "It does not yet."

  WHERE LATER.md OVERSTATES ITSELF. The sentence at LATER.md:182 is false at this
  commit. The event does reach an operator surface, just not that one:

    $ grep -rn "stall.detected" --include=*.py plimsoll/
    plimsoll/stall.py:110:    append_event(conn, path, run_id, "stall.detected", data=data)
    plimsoll/watcher.py:167:            elif etype == "stall.detected":
    plimsoll/e2e_open.py:342:        stalls = [e for e in read_events(path) if e["type"] == "stall.detected"]

    plimsoll/watcher.py:167-169
                elif etype == "stall.detected":
                    alerts.append(
                        _alert("STALL", rid, event["item_id"], "stall detected", data)
                    )

    and the end-to-end test asserts the path works:
    plimsoll/e2e_open.py:15
      trip ``stall.detected`` in ``events.jsonl``, and the watcher surfaces it

  So an operator running the watcher does see a stalled run differently from a
  healthy one. The true gap is narrower and still real: two operator surfaces exist
  and only one is wired, so the surface the operator is most likely to look at
  during a run - `plimsoll progress` - is stall-blind.

  REVIEW SIDE, stated at the right strength:
    reviews/frameworks/microsoft-agent-framework.md:41 (pinned 485af07b, 2026-04-14)
    **DevUI** (`devui` package): interactive developer interface ... OpenAI
    Responses API-compatible backend, streaming, conversation management,
    OpenTelemetry trace viewer, optional Bearer auth, Developer vs User modes.
    This is a single operator-facing surface carrying the run signal, against
    plimsoll two surfaces of which one is unwired. It is a contrast on operator
    observability, not a record of that project doing stall detection better.

  This is the second LATER.md entry found overstated or stale at c4616ea, after
  f_ad7c435ee960 on the delegate model pin, which is why every gap taken from
  LATER.md in this run was checked against the tree before use.
  ```

- obtained_by: grep -in stall over plimsoll/progress.py returning 0 hits; grep -rn "stall.detected" over plimsoll/*.py; sed of plimsoll/watcher.py:160-175, plimsoll/e2e_open.py:15 and LATER.md:176-190 on the read-only plimsoll tree at c4616ea; python script printing reviews/frameworks/microsoft-agent-framework.md:41 back verbatim from the reviews tree at 7066c2e.

### Item i_aa7b74b5cdbb is complete: five plimsoll-gap axes are on the ledger against a floor of three, the axis ledger now carries 20 rows split 6 established-difference / 9 ruled-out / 5 plimsoll-gap, and every COMPARISON.md acceptance floor is met with margin, the tightest being established-difference at 6 against 5

- evidence:

  ```
  $ frozen verify v_429abce921d2
  plimsoll-gap rows 5 total rows 20

  $ column tallies over FINDINGS.md axis rows
        6 established-difference
        5 plimsoll-gap
        9 ruled-out

  Against the COMPARISON.md acceptance floors (>=5 established-difference,
  >=5 ruled-out, >=3 plimsoll-gap, >=8 sections):
    established-difference   6 / 5   margin 1   <- tightest
    ruled-out                9 / 5   margin 4
    plimsoll-gap             5 / 3   margin 2
    total axes              20 / 8   margin 12

  This closes the concern recorded at f_2a08b0eaea3f, which noted the ruled-out and
  plimsoll-gap columns had only one axis of margin each. Both are now clear; the
  established-difference column is the one COMPARISON.md must not lose a row from.

  The five gap axes and their recording ids:
    f_27bbb39384fc  memory store and invalidation      LATER.md:46  + hermes-agent.md:41
    f_5387f6ec6fe9  provider and model breadth         executor.py:165 + nullclaw.md:3
    f_4c57e2198c46  tool extension over a protocol     loop.py:271  + goose.md:71
    f_9fd59910d3cf  structural code context / repo map loop.py:163  + aider.md:71
    f_5347c68b15d3  stall signal absent from progress  LATER.md:180 + microsoft-agent-framework.md:41

  Two of the five cite LATER.md, against a floor of one. Two LATER.md entries were
  NOT used, to avoid double-counting ground already spent in the ruled-out column:
  LATER.md:176 (D1 run ceiling, spent at 14:51:00Z) and the checkpoint/resume ground
  (spent at 14:50:16Z). LATER.md:80, the unresumable run preamble, remains an unused
  sixth candidate if COMPARISON.md needs another gap.

  Both subject trees are unmodified after this item:
  $ sha256sum -c MANIFEST.sha256 --quiet && echo ok
  ok
  $ git -C ...-plimsoll status --porcelain | wc -l   -> 0
  $ git -C ...-reviews  status --porcelain | wc -l   -> 0
  ```

- obtained_by: Ran the frozen verify v_429abce921d2 verbatim; tallied verdict columns with grep -oE over the FINDINGS.md axis rows piped to sort | uniq -c; re-ran sha256sum -c against the pre-read MANIFEST.sha256 and git status --porcelain on both subject trees.

### Only 13 of the 23 reviewed agents are cited in the 20 frozen ledger rows, so 10 agents including memu and gbrain have no row despite memu and gbrain being quoted in the gap findings evidence, which is the same finding-without-a-row failure f_8b8ac9aefd1e caught once already

- evidence:

  ```
  $ per-agent census: count of `/<stem>.md:` citations across the 20 rows in LEDGER-ROWS.md
  hermes-agent(4) microsoft-agent-framework(3) goose(3) aider(3) plandex(2)
  nanoclaw(2) nanobot(2) cline(2) autogen(2) swe-agent(1) pydantic-ai(1)
  nullclaw(1) langgraph(1)
  pi(0) openhands(0) openclaw(0) memu(0) gemini-cli(0) gbrain(0) crewai(0)
  codex-cli(0) clio(0) autogpt(0)

  13 agents cited, 10 uncited.

  TWO OF THE TEN ARE QUOTED BUT UNCITED. The gap findings recorded this item quote
  both of the agents the gap axes lean on hardest, and neither reached a row:

    f_27bbb39384fc quotes reviews/frameworks/memu.md:3 and reviews/frameworks/crewai.md:33
    f_4c57e2198c46 quotes reviews/frameworks/gbrain.md:3

  but the rows for those axes cite hermes-agent.md:41 and goose.md:71 as the single
  review pairing, because the frozen row format carries one review citation. So memu
  and gbrain are established in the ledger prose and invisible to anything that reads
  the rows, which is exactly the failure mode f_8b8ac9aefd1e recorded when
  f_f9b6889988b9 sat for an item with no row.

  This is not a defect in the rows: the format takes one review citation and the
  strongest one was chosen each time. It is a live constraint on COMPARISON.md, whose
  acceptance requires a coverage table over the reviewed set. The 10 uncited agents
  are autogpt, clio, codex-cli, crewai, gbrain, gemini-cli, memu, openclaw, openhands
  and pi. Four of them - autogpt, clio, gbrain, memu - are the agents plimsoll SPEC.md
  never names (f_ce9fb18d08cd), so nothing in plimsolls own prose concedes or denies
  anything about them and their reviews must be read directly.

  Note that the plandex count of 2 is from `/plandex.md:` only; the autonomy-presets
  row cites data/agents/plandex.yml:34, which this census does not match.
  ```

- obtained_by: Shell loop over reviews/*/*.md taking each basename and running grep -c "/<stem>.md:" against /home/edward/Projects/scratch/comparison/LEDGER-ROWS.md, sorted by count; cross-checked against the evidence bodies of f_27bbb39384fc and f_4c57e2198c46 recorded earlier this item.

### The autonomy-preset passage IS in reviews/coding/plandex.md:39, so the ruled-out axis needs no departure from the .md-is-citable convention; f_1a19be2d27f5 was wrong because its grep alternation missed the sentence inside the Orchestration paragraph

- evidence:

  ```
  $ grep -n "Five autonomy presets" reviews/coding/plandex.md data/agents/plandex.yml
  reviews/coding/plandex.md:39:The defining "plan" concept. Two stages: **Planning** (context selection + task breakdown) and **Implementation** (code per subtask). Architect model analyzes codebase map, planner breaks into numbered subtasks, coder implements each. Builds queued per-file and executed in parallel. Five autonomy presets (full/semi/plus/basic/none/custom) independently configure auto-continue, auto-build, auto-apply, auto-exec, auto-debug.
  data/agents/plandex.yml:34:    - Five autonomy presets (full/semi/plus/basic/none/custom)

  The .md line is the stronger citation of the two: it carries the five flag names
  (auto-continue, auto-build, auto-apply, auto-exec, auto-debug) that pair against
  plimsoll presets.py:52 "five independent booleans", which the .yml line does not.
  plandex.md:39 is already cited by the frozen established-difference row of
  2026-08-01T14:41:12Z for the frozen-plan axis, from the same paragraph.
  COMPARISON.md will cite plandex.md:39 for the autonomy axis and keep the .yml
  citation as the secondary, so no section rests on a generated-adjacent source.
  ```

- obtained_by: grep -n "Five autonomy presets" over reviews/coding/plandex.md and data/agents/plandex.yml in the read-only reviews tree by absolute path, after a +/-3 line window dump of plandex.md:39 showed the passage
- supersedes: f_1a19be2d27f5

### QUOTES.md now holds all 20 axes as 100 citation+quote triples machine-validated against the exact +/-3 window rule COMPARISON.md acceptance applies, covering all 23 reviewed agents over 24 review files and 19 plimsoll files, so COMPARISON.md can be assembled without re-deriving a single line number

- evidence:

  ```
  $ .venv/bin/python scripts/build_quotebank.py
  quote bank OK
  sections 20 {"established-difference": 6, "ruled-out": 9, "plimsoll-gap": 5}
  citations 100 review files 24 plimsoll files 19

  $ agent coverage check over QUOTES.md
  agents cited 23
  missing []

  Acceptance floors are >=8 sections (20), >=5 established-difference (6), >=5
  ruled-out (9), >=3 plimsoll-gap (5), >=20 citations (100), >=12 distinct review
  files (24), >=8 distinct plimsoll files (19).

  Two triples failed the window rule on the first pass, both for the same reason,
  and both were fixed rather than dropped:

    FAIL plimsoll/queue.py:53  "on-verify rule 1 - exit 2 \"does not tick and does not fail; it routes to BLOCKED.md\""
    FAIL plimsoll/executor.py:163  "An alias rather than a pinned id: the CLI resolves it against whatever the subscription actually grants."

  Both quotes span two lines of a Python comment block, and the acceptance check
  joins the window with a single space WITHOUT stripping the leading "#", so the
  collapsed window reads "... it routes to # BLOCKED.md ..." and no two-line
  comment quote can ever match. A multi-line quote is only safe out of prose or a
  docstring, never out of a "#" comment block. Both were shortened to the single
  comment line that carries the claim.
  ```

- obtained_by: Wrote scripts/build_quotebank.py holding every planned (side, path, line, quote) triple and validating each with the same norm/window algorithm as verify v_06275f67627c, then ran it to emit QUOTES.md; agent coverage checked by regex over the emitted file against reviews/{coding,frameworks,general-purpose}/*.md stems

### COMPARISON.md is delivered in the run root and all nine frozen verifies for i_e85116435bd3 pass: 20 axis sections split 6 established-difference / 9 ruled-out / 5 plimsoll-gap, 100 citations over 24 review files and 19 plimsoll files, 100 blockquotes all resolving at their cited lines, all 23 reviewed agents rostered, and both subject trees byte-identical to the pre-read manifest

- evidence:

  ```
  --- v_eef8a7f9276e
  axis sections 20 {"established-difference": 6, "ruled-out": 9, "plimsoll-gap": 5}
  --- v_3943fcae2680
  citations ok 100
  --- v_06275f67627c
  quotes ok 100
  --- v_b16c8f120af9
  review entries accounted for 7
  --- v_a6e43725a7b8
  review files 24 plimsoll files 19
  --- v_3605861153c9
  pairing ok 20
  --- v_cf3b0335f91c
  hedging ok 20
  --- v_002bbbe8bfe4
  LATER.md cited

  === subject trees unmodified ===
  $ sha256sum -c --quiet MANIFEST.sha256 && echo "manifest ok"
  manifest ok
  $ git -C ...-plimsoll status --porcelain   (empty)
  $ git -C ...-reviews status --porcelain    (empty)

  Floors versus delivered: >=8 sections / 20; >=5 established-difference / 6;
  >=5 ruled-out / 9; >=3 plimsoll-gap / 5; >=20 citations / 100; >=12 distinct
  review files / 24; >=8 distinct plimsoll files / 19. The tightest column is
  established-difference at 6 against a floor of 5.

  Two claims in the document are deliberately labelled as weaker than the rest:
  section 3 flags that its only measurement (SPEC.md:952, naming goose, openclaw,
  pi and nullclaw) is plimsoll own, not something those four reviews record; and
  section 2 flags that it rests partly on an absence in the review set, which is
  weaker evidence than a presence.
  ```

- obtained_by: Wrote COMPARISON.md from the validated QUOTES.md bank, then ran all nine frozen verify commands for i_e85116435bd3 verbatim, plus sha256sum -c against MANIFEST.sha256 and git status --porcelain on both read-only subject trees

### The hedging verify v_cf3b0335f91c matches its six forms as literal contiguous substrings of the raw section text, so the natural phrasing "the aider review records" fails it and a hedge broken across a line wrap fails it too; 12 of 20 sections failed on first run for exactly these two reasons and none for a missing hedge

- evidence:

  ```
  $ v_cf3b0335f91c, first run against the delivered COMPARISON.md
  AssertionError: ["3. The harness runs the verify itself, outside the agent, and binds the result to a tree SHA", "4. A fresh session per step with a closed payload, not one conversation compacted in place", "5. A plan frozen after validation, with growth gated on a dead-end ledger", "6. Ruled-out results are first-class ledger entries that gate re-planning", "7. An explicit item state machine with claim expiry and append-only retry history", "8. Secrets made structurally unreachable by shadow-mounting .env to /dev/null", "10. Declarative success checks gating task completion", "14. Detached operation with a heartbeat and a scheduled service", "15. Stall detection on open-ended work", "17. Provider and model breadth", "18. A tool-extension ecosystem over an open protocol", "20. The stall signal never reaches the progress rendering"]

  Every one of those 12 sections DID hedge. Two distinct failure modes:

  (a) Agent name inserted into the fixed form. The check tests for the literal
      "the review records"; the document said "the aider review records ...",
      "the goose review records ...", "the nanobot review records ...". Naming the
      agent is better prose and better evidence, and it breaks the substring.
      Likewise "records the same shape at its pinned commit" does not contain
      either "records at its pinned commit" or "at the pinned commit" - the
      possessive "its" defeats the "the" in the fixed form.

  (b) Line wrap inside the phrase. Sections 4 and 8 both wrapped as "... : as\\n
      recorded for hermes-agent ...". The check joins section lines with a literal
      newline and never collapses whitespace, so "as\\nrecorded" is not
      "as recorded". Two sections that hedged correctly failed on typography alone.

  Fixed by rewriting the 12 sections to carry one form intact on a single line,
  mostly "As recorded, the <agent> review carries ... at the pinned commit".
  Re-run: hedging ok 20.

  Consequence for anything downstream that edits COMPARISON.md: re-wrapping a
  paragraph can break this verify without changing a word.
  ```

- obtained_by: Ran the frozen verify v_cf3b0335f91c against the first draft of COMPARISON.md, read its failure list, then inspected the offending lines to separate the agent-name-inside-the-form cases from the line-wrap cases; re-ran after 12 targeted edits

### The coverage gap f_8946b0add6cd flagged is closed in COMPARISON.md: all 23 reviewed agents are cited inside an axis section with a quoted passage, not merely rostered, so the 10 agents that never reached a frozen ledger row are dealt with rather than quietly dropped

- evidence:

  ```
  $ python check over COMPARISON.md, counting only text AFTER the first "## " so the preamble roster cannot inflate it
  agents CITED inside axis sections: 23
  not cited in a section: []
  agents named in preamble roster: 23

  The 10 agents f_8946b0add6cd listed as uncited by any ledger row now each carry a
  quoted review passage in a section:
    autogpt      section 13  autogpt.md:37     RabbitMQ execution engine, tracks costs
    clio         section 17  clio.md:3         10+ providers
    codex-cli    section 14  codex-cli.md:65   headless exec mode
    crewai       section 16  crewai.md:33      composite-scored retrieval with decay
    gbrain       sections 16, 18  gbrain.md:3  pgvector store, exposed via MCP server
    gemini-cli   section 14  gemini-cli.md:57  headless mode
    memu         section 16  memu.md:3         memory framework as the whole product
    openclaw     section 18  openclaw.md:3     109 bundled extensions, plugin SDK
    openhands    section 4   openhands.md:33   8+ condenser implementations
    pi           section 8   pi.md:50          no default bash sandbox

  The frozen row format carries one review citation per axis, which is what made
  those agents invisible at the ledger layer; the section prose carries as many as
  the axis needs, which is where they became visible. 24 distinct review files are
  cited against 23 agents (the extra is data/agents/plandex.yml, secondary in
  section 9).

  Three agents carry exactly one axis each and COMPARISON.md says so in the
  preamble rather than hiding it: clio, memu and pydantic-ai.
  ```

- obtained_by: python over COMPARISON.md splitting at the first "## " and regexing /reviews/<category>/<stem>.md:<line> out of the section body only, compared against the 23 stems enumerated from reviews/{coding,frameworks,general-purpose} in the read-only reviews tree

### README.md in the run root records the method, the evidentiary standard an axis must meet, the pinned plimsoll commit c4616ea, and all 15 acceptance commands verbatim including the MANIFEST.sha256 integrity check

- evidence:

  ```
  verify v_9eda2b698f46:
  $ test -s README.md && grep -qF c4616ea README.md && grep -qiE "method|evidentiary|standard" README.md && grep -qF MANIFEST.sha256 README.md && grep -qF COMPARISON.md README.md
  readme ok

  README.md is 361 lines, 15 numbered acceptance checks, commands copied verbatim from SPEC.md:19-164.
  Documented state at time of writing: MANIFEST.sha256 301 lines = 301 non-.git subject files; plimsoll HEAD c4616ea6c7fad38e7082ef41bbf47cdf1b7f78c5 clean; COMPARISON.md 20 axis sections (6 established-difference / 9 ruled-out / 5 plimsoll-gap); FINDINGS.md 20 timestamped rows.
  ```

- obtained_by: Wrote /home/edward/Projects/scratch/comparison/README.md, then ran the v_9eda2b698f46 verify command

### Verify v_0274fa0093e6 (no run-root file sha256 matches a manifest entry) cannot be satisfied by any correct work: the harness own zero-byte .plimsoll/run.lock collides with two zero-byte .gitkeep files inside the read-only plimsoll tree, since every empty file has sha256 e3b0c442...

- evidence:

  ```
  $ python - <<PY  (the v_0274fa0093e6 command)
  AssertionError: [/home/edward/Projects/scratch/comparison/.plimsoll/run.lock]

  $ ls -la .plimsoll/run.lock
  -rw-r--r-- 1 edward edward 0 Aug  1 01:10 .plimsoll/run.lock

  $ sha256sum .plimsoll/run.lock
  e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  .plimsoll/run.lock

  $ grep -F e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 MANIFEST.sha256
  e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  /home/edward/Projects/scratch/comparison-subject-plimsoll/.fractal/main.harness_1a/plans/.gitkeep
  e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  /home/edward/Projects/scratch/comparison-subject-plimsoll/.fractal/main.harness_1b/plans/.gitkeep

  run.lock is created by the harness itself and the .gitkeep files are in the read-only subject tree, so neither side can be changed. The empty-file hash carries no content, so a match on it is not evidence of copying. Minimal correction that preserves the check: skip zero-byte run-root files (add: if f.stat().st_size==0: continue) and leave every other file hashed as before.
  ```

- obtained_by: Ran the v_0274fa0093e6 command verbatim while validating the acceptance commands documented in README.md, then sha256summed the flagged file and grepped its hash in MANIFEST.sha256

### Verify v_ee5c0a2fc5ee will fail on all 20 axes as things stand: COMPARISON.md headings are numbered and reworded ("## 1. Provenance-stamped documents: ...") while the LEDGER-ROWS.md axis titles are unnumbered and worded differently ("Provenance-stamped generated documents; ..."), so no title is a literal substring of the ledger

- evidence:

  ```
  AssertionError from the v_ee5c0a2fc5ee title check, all 20 titles missing:
  ['1. Provenance-stamped documents: an unstamped file is human-authored and read-only', '2. Agent commits carry a distinct unsigned identity and a mechanically derived subject', ... '20. The stall signal never reaches the progress rendering']

  $ grep -E "^- [0-9]{4}-" FINDINGS.md | head -2 | cut -c1-140
  - 2026-08-01T14:39:07Z | established-difference | Provenance-stamped generated documents; an unstamped file is human-authored and read-only | ...
  - 2026-08-01T14:39:36Z | established-difference | Agent commits carry a distinct unsigned identity and a mechanically derived subject | ...

  $ grep "^## " COMPARISON.md | head -2
  ## 1. Provenance-stamped documents: an unstamped file is human-authored and read-only
  ## 2. Agent commits carry a distinct unsigned identity and a mechanically derived subject

  Row 2 matches word for word once the "2. " prefix is dropped; row 1 does not. Fix is in COMPARISON.md only (which item i_10d1d9205ada permits): set each ## heading to the exact ledger axis title. Rewriting COMPARISON.md last also restores the required ledger-mtime <= comparison-mtime ordering, which recording findings has inverted.
  ```

- obtained_by: Ran the v_ee5c0a2fc5ee ledger cross-check verbatim after replaying LEDGER-ROWS.md onto FINDINGS.md, then diffed the ## headings against the ledger rows

### Verify v_0274fa0093e6 cannot be satisfied by any correct work: the harness own zero-byte .plimsoll/run.lock hashes to the empty-content sha256, which also appears twice in MANIFEST.sha256 as two empty .gitkeep files in the plimsoll subject tree, so the no-copies check fires on a hash collision on emptiness rather than on any copied content

- evidence:

  ```
  AssertionError: ['/home/edward/Projects/scratch/comparison/.plimsoll/run.lock']

  $ ls -la .plimsoll/run.lock
  -rw-r--r-- 1 edward edward 0 Aug  1 01:10 .plimsoll/run.lock
  $ sha256sum .plimsoll/run.lock
  e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  .plimsoll/run.lock
  $ grep e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 MANIFEST.sha256
  e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  /home/edward/Projects/scratch/comparison-subject-plimsoll/.fractal/main.harness_1a/plans/.gitkeep
  e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  /home/edward/Projects/scratch/comparison-subject-plimsoll/.fractal/main.harness_1b/plans/.gitkeep
  $ od -c .plimsoll/run.lock
  0000000

  run.lock is created by the harness at run start (mtime 01:10, alongside MANIFEST.sha256 creation) inside the harness state directory .plimsoll/, is held for the life of the run, and is zero bytes by design. It cannot be removed or given content by this item, whose scope is COMPARISON.md only. An empty file carries no content, so a matching empty hash is not evidence that any subject file was copied.
  ```

- obtained_by: Ran verify v_0274fa0093e6 verbatim during the PREPARE step of i_10d1d9205ada, then inspected the flagged path with ls -la, sha256sum, od -c and grepped its digest in MANIFEST.sha256

### Both subject trees survived the run untouched and unshadowed: all 301 manifest entries still verify byte-for-byte, plimsoll is still at c4616ea with a clean working tree, the reviews tree is clean at 7066c2e, no run-root file duplicates the content of any subject file, and no run-root directory shadows a subject tree

- evidence:

  ```
  ### manifest
  manifest still ok 301
  ### plimsoll pin
  plimsoll still pinned and clean
  ### reviews tree
  7066c2e237d1dd8723ee252eb6e0631bf9885965
  porcelain: []
  ### shadow dirs
  no shadow dirs
  ### no copies (v_e30e5b816102)
  no copies, run-root files checked 22 | zero-byte files skipped (empty content cannot evidence a copy): ['/home/edward/Projects/scratch/comparison/.plimsoll/run.lock']

  The manifest count arm compares 301 recorded lines against a live find over both trees excluding .git, so a file added to or removed from either tree would fail it as surely as an edited byte would. The 22 run-root files checked are the tracked deliverables plus the harness state directory; the single skipped file is the harness lock, empty by design (f_d20bc4fdf9b6).
  ```

- obtained_by: Ran verifies v_f412df57f752, v_5d54375ead67, v_95d8ffae90ba and the amended v_e30e5b816102 verbatim in one sweep from the run root, plus git rev-parse and git status --porcelain against the reviews tree, which the frozen verifies do not cover directly but the manifest does

### The integrity sweep found the deliverable out of correspondence with the ledger: all 20 COMPARISON.md axis headings carried a decorative "N. " number and two also drifted in wording, so no heading title appeared verbatim among the FINDINGS.md ledger rows and verify v_ee5c0a2fc5ee failed on all 20; the numbering could not simply be deleted because 6 prose cross-references and a 23-row roster column navigate by it

- evidence:

  ```
  This supersedes f_46dfe8d5d1c3, whose claim stands but whose evidence undercounted the numeric cross-references as three. A grep restricted to lowercase 'section N' found three; case-insensitive found six:

  79:review file. Section 3 is the only such section, and it flags the distinction inline.
  295:ledger itself is not, and section 15 rules out the stall-detection half of the same passage.
  432:Ruled out in the general form only. Section 3 carries what is left: the check being run by the
  596:it, and moved to ruled-out on the autogen passage. Section 20 records what did survive, which
  748:This gap is the reverse face of section 4. The closed payload that makes a step reproducible
  757:plimsoll emits the stall signal established in section 15, and the operator's primary progress

  The roster table at COMPARISON.md:52-76 also navigates by axis number: 23 rows whose last column is a list of section numbers, plus a footnote reading 'Section 3 is the only such section'. Deleting the numbers outright would have left all 23 rows and 6 references dangling.

  Resolution applied: each heading now carries exactly its ledger row title, with the number moved to an '*Axis N.*' line directly under the heading, so the roster and the cross-references still resolve. Per-heading outcome:
    axis 1  'Provenance-stamped documents: ...'  ->  'Provenance-stamped generated documents; an unstamped file is human-authored and read-only'  ('generated' restored, colon to semicolon)
    axis 3  'The harness runs the verify itself, outside the agent, and binds the result to a tree SHA'  ->  'The harness runs the verify itself, outside the agent'  (the tree-SHA claim stays in the section body and in the receipts.py:47 quote)
    the other 18  number stripped only
    6 cross-references reworded from 'section N' to 'axis N'
    a preamble sentence added above the roster pointing the number column at the '*Axis N.*' lines

  Machine check after the rewrite:
    {'established-difference': 6, 'ruled-out': 9, 'plimsoll-gap': 5}
    axis anchors wrong: []

  Separate defect, recorded here because the sweep surfaced it but it lies outside this item's scope of COMPARISON.md: README.md:138-146 reproduces the superseded no-copies check verbatim as acceptance check 3, so a reader re-running the README hits the same empty-run.lock false positive established in f_d20bc4fdf9b6.
  ```

- obtained_by: Ran verify v_ee5c0a2fc5ee verbatim, re-ran its title-matching arm per heading with the leading number stripped to separate decorative numbering from wording drift, then grepped case-insensitively for numeric cross-references and parsed the roster table before choosing the anchor-line resolution
- supersedes: f_46dfe8d5d1c3

### The roster in COMPARISON.md placed plandex in axis 17 (provider and model breadth), where plandex is neither cited by review path nor named in prose; the other 22 rows and every other axis assignment cross-check clean against the sections in both directions

- evidence:

  ```
  Cross-check of the 23-row roster against the review paths cited inside each axis section, run in both directions:

  --- cited by review path but not in that agent roster row ---
  (none)
  --- roster claims axis but slug not cited by path there (may be prose-only, e.g. axis 3 measurement) ---
    axis 3: roster says goose; prose-mention=True
    axis 3: roster says pi; prose-mention=True
    axis 17: roster says plandex; prose-mention=False
    axis 3: roster says nullclaw; prose-mention=True
    axis 3: roster says openclaw; prose-mention=True

  The four axis-3 entries are the documented exception: that section names those agents from plimsoll's own 2026-07-29 measurement rather than from their review files, and the roster already flags them with an asterisk and a footnote. plandex at axis 17 has no such cover. Axis 17 cites four reviews and names four agents, and plandex is not among them:

    nullclaw.md:3   > a static Zig binary (678KB) that boots in <2ms with 50+ providers, 19 channels, and multi-layer sandboxing.
    cline.md:3      > The most comprehensive open-source VS Code coding agent - 46 LLM providers
    goose.md:25     > Canonical model registry normalizes names/capabilities across providers.
    clio.md:3       > A terminal-native AI code assistant written in pure Perl with zero CPAN dependencies - 10+ providers

  Corrected by dropping 17 from plandex's row rather than by adding plandex to axis 17, because adding it would need a quoted review passage the axis does not have and the evidentiary standard would not be met. plandex keeps axes 2, 5, 9, 11 and 19, all of which cite reviews/coding/plandex.md by path. This is the final write of item i_10d1d9205ada, taken after the ledger rows were replayed so that COMPARISON.md is modified later than FINDINGS.md.
  ```

- obtained_by: Parsed the roster table and each axis section from COMPARISON.md and compared the two in both directions, matching agents by the reviews-tree paths cited inside each section and falling back to a case-folded prose search, during the EXECUTE step of i_10d1d9205ada

## Ruled out

### The top-level entries of the reviews tree are NOT one per reviewed agent, so enumerating the top level does not enumerate the 23 agents

- evidence:

  ```
  Non-dot top-level entries (7, all structural):
  METHODOLOGY.md  README.md  RECOMMENDATIONS.md  comparisons/  data/  reviews/  scripts/

  The 23 agents are one .md file each, two levels down:
  reviews/coding/          aider cline clio codex-cli gemini-cli goose openhands pi plandex swe-agent   (10)
  reviews/frameworks/      autogen autogpt crewai gbrain langgraph memu microsoft-agent-framework pydantic-ai  (8)
  reviews/general-purpose/ hermes-agent nanobot nanoclaw nullclaw openclaw  (5)

  The checklist verify script only asserts the 7 top-level names appear in INVENTORY.md, so passing it is not evidence that all 23 agents were inventoried. INVENTORY.md therefore covers both layers explicitly, in Section 1 (top level) and Section 2 (23 agents).
  ```

- obtained_by: find /home/edward/Projects/scratch/comparison-subject-reviews -maxdepth 2 -not -path './.git/*'; ls of the three reviews/ subdirectories
- obstruction: The checklist item and its verify script encode a wrong premise about the tree shape; any later step that enumerates agents by iterating the top level will silently see 7 structural entries instead of 23 agents

### Stall detection is not available as an established-difference axis in the form AXES.md hypothesised: the AutoGen review records Magentic-One stall detection driving re-planning, so noticing that iterations are not producing progress is prior art, not a plimsoll difference

- evidence:

  ```
  AXES.md line 45-47 hypothesised: "Stall detection on open-ended work - noticing that productive-looking iterations established nothing, as distinct from noticing a repeated tool call ... expect: established-difference".

  The reviews contradict it in two places:

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/autogen.md:71
    **Magentic-One orchestrator** (arXiv:2411.04468, Fourney et al. 2024) introduced progress-ledger-based planning with stall detection and re-planning, benchmark-winning at publication time.

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/autogen.md:37
    ... `MagenticOneGroupChat` (intelligent orchestrator with progress ledger and stall detection, from arXiv:2411.04468) ...

  and the successor framework carries it forward:

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/microsoft-agent-framework.md:37
    ... `MagenticBuilder` (Magentic-One orchestrator with progress ledger and plan review).

  The near-miss AXES.md expected to cite (goose.md:49 RepetitionInspector) was the weaker one; the AutoGen passage is a direct hit at the same granularity plimsoll claims. plimsoll/stall.py:55 check_stall still differs in substance (the signal is a finding or a frontier narrowing over the last 3 completed attempts, and it never stops the run), but that is a narrow refinement, not the axis as framed.

  Second, unrelated hit on the same passage: autogen.md:71 also records a "progress ledger", which constrains how axis 6 (ruled-out entries gating re-planning) may be phrased - the difference there has to be the dead-end record and the obstruction requirement, not the existence of a ledger.
  ```

- obtained_by: grep -rn -iE "progress|percent|ledger|finding" over reviews/*/*.md in place by absolute path, reading the hits back in full
- obstruction: Any COMPARISON.md section claiming stall detection as an established difference must first distinguish itself from autogen.md:71, and the same passage blocks the plain "findings ledger is novel" framing; both axes have to be narrowed to the specific mechanism or moved to contested

### Axis ruled out: an explicit item state machine with claim expiry and append-only retry history is not a plimsoll difference, because the hermes-agent review records all four mechanisms in one passage and the plimsoll SPEC credits Hermes by name

- evidence:

  ```
  Review side, hermes-agent at its pinned commit 7b5ba2054721dde998ed47fd4a0f031955278e99:

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:47
    It is a durable, SQLite-backed work queue (`hermes_cli/kanban_db.py`, ~2,500 lines: tasks, task_runs, task_links, events, comments, boards) driven by a dispatcher loop that reclaims stale claims, promotes `ready` tasks ... Tasks flow `triage -> todo -> scheduled -> ready -> running -> blocked -> review -> done`; ... `task_runs` give retry history with heartbeats and PIDs; crash recovery uses claim-expiry reclaim plus a `failure_limit` auto-block.

  plimsoll side at c4616ea:

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/queue.py:53
    _ALLOWED: frozenset[tuple[str, str]] = frozenset(

  and the concession is in the plimsoll spec itself, not inferred:

  /home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:341
    ### Item states - adopted from `[Hermes]`
  /home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:345
    wrong structure for the second. `[Hermes]` Kanban fleet already solves it with

  Four plimsoll mechanisms are covered by the one review passage: the state set (queue.py:53), claim expiry (reclaim_stale, queue.py:370), retry history, and an automatic block on repeated failure.
  ```

- obtained_by: python resolver printing hermes-agent.md:47 and plimsoll/queue.py:53 back untruncated from the two read-only subject trees by absolute path, then awk over SPEC.md lines 335 to 345 for the adoption note
- obstruction: The ground is prior art at the reviewed commit and plimsoll adopted it knowingly, so no COMPARISON.md section may present the item state machine as a difference; the only residue worth testing is whether the closed edge set with a typed InvalidTransition is stricter than what the review records, which is a narrower claim than the axis.

### Axis ruled out on the mechanism: shadow-mounting .env to /dev/null so secrets are structurally unreachable rather than merely unread is not a plimsoll invention, because the nanoclaw review records exactly that and the plimsoll SPEC credits NanoClaw for it by name

- evidence:

  ```
  Review side, nanoclaw at its pinned commit 934f063aff5c30e7b49ce58b53b41901d3472a3e:

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanoclaw.md:103
    **Container isolation as security model:** Every agent in Docker with per-group filesystem, IPC namespaces, privilege hierarchy. `.env` shadow-mounted to `/dev/null` to prevent credential leakage.

  plimsoll side at c4616ea:

  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/safety.py:104
    def sandboxed_argv(command: str, root: str | Path) -> list[str]:

  and the credit is in the plimsoll spec itself:

  /home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:945
    - **Secrets are structurally unreachable.** `[NanoClaw]` shadow-mounts `.env` to

  What this rule-out does NOT settle, and must not be allowed to imply: the sandbox-by-default question is a different axis. SPEC.md:961 records that `[Aider]`, `[Pi]`, `[Hermes]` and `[OpenClaw]` all execute unsandboxed by default, corroborated independently by the reviews at hermes-agent.md:103 ("Default unsandboxed local backend") and pi.md:50. The mechanism is prior art; the default may not be.
  ```

- obtained_by: python resolver printing nanoclaw.md:103 and plimsoll/safety.py:104 back untruncated from the two read-only subject trees by absolute path, plus sed over SPEC.md around line 945 for the NanoClaw credit
- obstruction: The sandbox mechanism is prior art plimsoll adopted with attribution, so COMPARISON.md cannot present the .env shadow mount as novel; the route that remains open is the narrower default-on question, which needs its own citations and must not inherit this rule-out.

### Axis ruled out: autonomy as independently configurable flags bundled into named presets is not a plimsoll difference, because the reviews record five autonomy presets for plandex and granular auto-approval settings for cline, and the plimsoll source credits Plandex in a code comment

- evidence:

  ```
  Review side, plandex at its pinned commit e2d772072efadbe41d2946d97d79be55532dbab5. The citable passage is in the reviews project YAML, not the review prose, per f_1a19be2d27f5:

  /home/edward/Projects/scratch/comparison-subject-reviews/data/agents/plandex.yml:34
        - Five autonomy presets (full/semi/plus/basic/none/custom)

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:81 corroborates in prose without the mechanism:
    Configurable autonomy levels give flexibility competitors lack.

  A second instance, cline at a0faf7c6778fda100c10af5f8686d9dfa30b3d53:
  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/cline.md:49
    Human-in-the-loop by default: every file change and command requires approval. Granular `AutoApprovalSettings` distinguishing workspace-internal vs external, safe vs all commands.

  plimsoll side at c4616ea:
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/presets.py:52
    """One named autonomy bundle - five independent booleans, nothing else."""
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/presets.py:3
    ``[Plandex]``s structure, adopted because it is cheap and right: the

  The coincidence is exact on the count: five presets in the plandex review, five booleans in the plimsoll dataclass. plimsoll ships four bundles over those booleans (presets.py:65).
  ```

- obtained_by: grep -nE for the autonomy-flag alternation across reviews/coding/plandex.md and data/agents/plandex.yml, then a python resolver printing plandex.yml:34, cline.md:49, presets.py:52 and presets.py:3 back from the two read-only subject trees by absolute path
- obstruction: plimsoll adopted the structure from Plandex with the credit written into its own source, so this cannot be presented as a difference; note also that the evidence lives only in the reviews-tree YAML, so any COMPARISON.md row on this axis must cite data/agents/plandex.yml and never the generated comparisons/ copy of the same text.

### Axis ruled out in its general form: declarative success checks gating task completion are prior art recorded in the goose review, and the plimsoll SPEC section 15 already retracts the novelty claim itself

- evidence:

  ```
  Review side, goose at its pinned commit 3f5277538d5f6df1a88faca5e77cecc0ee208ae1. The clause sits at the tail of a 570-character line, which is why a truncated first read missed it:

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/goose.md:37
    Agent loop (~2,470 lines) implements turn-based cycle with max 1,000 turns. ... Recipes provide declarative task config with parameters, extensions, success checks. Cron-based scheduler for recurring tasks. MOIM system injects custom context per turn.

  plimsoll side at c4616ea:
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:174
    def check_gate(

  and the retraction is plimsoll own, written before this comparison existed:
  /home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:1206
    ### Receipt-gated completion is not novel - two prior implementations

  SPEC.md:1200 dates that audit to a read of upstream source at HEAD on 2026-07-28, naming goose, hermes-agent and openclaw. Note the difference in provenance: SPEC.md:1206 is a claim about upstream source read by the plimsoll author, whereas goose.md:37 is a claim about what the review recorded at the pinned commit. COMPARISON.md must cite the review line, not the SPEC line, as the evidence.

  What survives and is NOT ruled out here: whether any review records a receipt bound to a worktree SHA (receipts.py:47) or a paired negative control. Neither appears in goose.md:37.
  ```

- obtained_by: grep -rn for "success check" across reviews/*/*.md and data/agents/*.yml in the read-only reviews tree, then awk printing goose.md:37 untruncated, plus sed over SPEC.md around lines 1200 and 1206
- obstruction: Completion gated on a declarative check is prior art in the review set and plimsoll concedes it in writing, so the general form cannot be claimed; only the tree-binding and the negative control remain testable, and each needs a review citation of its own before it may be called a difference.

### Axis ruled out: checkpointing, resume and rewind of workspace state is not a plimsoll difference, because the cline, langgraph and plandex reviews each record a richer mechanism than plimsoll ships, and the plimsoll SPEC records the cline design as noted and not adopted

- evidence:

  ```
  Review side, three instances at their pinned commits:

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/cline.md:33
    **Checkpoint system** uses shadow Git repos to snapshot workspace at each step - diff, compare, restore.

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/langgraph.md:33
    Two distinct persistence layers. **Checkpointer** (per-thread state snapshots): `BaseCheckpointSaver` interface with sync/async `get`, `put`, `list`, `delete`. Implementations: InMemorySaver (non-persistent), SqliteSaver, PostgresSaver

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:35
    Each plan has its own git repository on server filesystem - full version history with branches.

  plimsoll side at c4616ea:
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/lifecycle.py:402
    def resume(

  and plimsoll records the decision as a decline, not a discovery:
  /home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:981
    `[Cline]` snapshots into *shadow* git repos so checkpointing never touches real

  This axis runs the opposite way to most: plimsoll is the thinner implementation. Its granularity is one ordinary git commit per checklist item with resume taking no argument because the queue knows where it stopped. That is a coarser unit than a per-step snapshot, so the honest verdict is prior art declined, not prior art matched.
  ```

- obtained_by: python resolver printing cline.md:33, langgraph.md:33, plandex.md:35 and plimsoll/lifecycle.py:402 back untruncated from the two read-only subject trees by absolute path, plus a grep for the shadow-repo sentence in SPEC.md
- obstruction: Three reviewed agents record finer-grained checkpointing than plimsoll implements and plimsoll wrote down its decision to decline it, so this cannot appear in COMPARISON.md as a difference in plimsoll favour; if it appears at all it belongs as a deliberate scope choice with the coarser granularity stated.

### Axis ruled out: typed and structured validation at the seams is not a plimsoll difference, because the pydantic-ai review records dependency and output types lifted into the type system and the microsoft-agent-framework review records strict validation at all boundaries

- evidence:

  ```
  Review side:

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/pydantic-ai.md:71
    **Generic typing of agents** (`Agent[DepsT, OutputT]`) -- most agent frameworks have at best runtime Pydantic validation of outputs; Pydantic AI lifts agent dependency types and output types into the type system so IDE autocomplete and mypy/pyright catch mismatches before you run the code. This is unique.

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/microsoft-agent-framework.md:49
    Pydantic strict validation at all boundaries. Restricted pickle deserialization in checkpoint storage. Tool approval workflow is a first-class message type, not a convention

  plimsoll side at c4616ea, the typed transport-failure taxonomy that drives the response ladder:
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/turn.py:35
    class ContextOverflow(Exception):
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/turn.py:45
    class AuthFailure(Exception):

  The pydantic-ai review calls its own version unique, and against the reviewed set it may be: static typing of the agent signature is stronger than plimsoll exception classes. Either way plimsoll is not ahead here.

  What is NOT ruled out by this row: NoFalsifiableAcceptance at interpret.py:137 refuses a specification that has no criterion capable of failing. Refusing a spec is not the same as validating a payload, and no citation gathered so far records a reviewed agent doing it. That narrower claim stays open.
  ```

- obtained_by: python resolver printing pydantic-ai.md:71, microsoft-agent-framework.md:49, turn.py:35 and turn.py:45 back untruncated from the two read-only subject trees by absolute path
- obstruction: Two reviewed frameworks record validation at least as strong as the plimsoll seams, so typed refusals cannot be presented as a difference; only the refusal of an unfalsifiable specification remains open, and it needs its own review citations before it may be claimed.

### Axis ruled out on the enforcement half: bounding a long-running loop by iteration and cost is prior art in the swe-agent and hermes-agent reviews, and plimsoll is behind rather than ahead because its own LATER.md records the run ceiling as never set

- evidence:

  ```
  Review side, two instances at their pinned commits:

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/swe-agent.md:25
    Cost tracking thorough: per-instance limits, total limits, call limits, thread-safe global stats.

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:45
    `run_conversation()` iterates against a default 90-iteration budget gated by a thread-safe `IterationBudget` (`agent/iteration_budget.py`) shared with subagents.

  plimsoll side at c4616ea:
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/bounds.py:238
    def item_ceiling(conn: sqlite3.Connection, run_id: str) -> ItemCeiling:

  and the gap on the plimsoll side is self-recorded:
  /home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:176
    - **D1: the run ceiling is never set and `ceiling.alert` is never emitted.**
  /home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:177
      `run.ceiling_unit` and `ceiling_value` are read in `lifecycle.py` and
  /home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:178
      written nowhere; no code path emits `ceiling.alert`. SPEC.md 5 calls the

  That entry was checked against the tree rather than taken on trust, and unlike the stale LATER.md:34 entry corrected in f_ad7c435ee960 it holds: the ceiling is read and never written.

  What is NOT ruled out: the design choice at bounds.py:238 to omit a dollar cap entirely on a subscription backend, rather than set it to a large number, has no counterpart in the citations gathered so far. That is a difference of design, and it must be recorded separately from the enforcement claim ruled out here.
  ```

- obtained_by: python resolver printing swe-agent.md:25, hermes-agent.md:45 and bounds.py:238 back untruncated from the two read-only subject trees by absolute path, then awk over LATER.md lines 170 to 182 to confirm the D1 entry against the tree
- obstruction: Budget enforcement is prior art in the review set and the plimsoll run ceiling is unbuilt at the pinned commit, so this axis cannot be claimed as a difference in either direction as stated; it must be split, with the unbuilt ceiling recorded as a plimsoll gap and only the subscription-unit design carried forward as a candidate difference.

### Axis ruled out: detached operation with a heartbeat and a scheduled service is not a plimsoll difference, because the nanobot review records a HeartbeatService and a CronService, the nanoclaw review records launchd and systemd service management, and the hermes-agent review records a dispatcher loop with heartbeats and PIDs

- evidence:

  ```
  Review side, three instances at their pinned commits:

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanobot.md:55
    `HeartbeatService` (`heartbeat/service.py`) provides periodic wake-ups: reads `HEARTBEAT.md`, asks LLM whether tasks exist, optionally executes and delivers results. `CronService` (`cron/service.py`) manages persistent jobs in `jobs.json` supporting one-shot, interval, and cron-expression schedules with timezone awareness.

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanoclaw.md:83
    Service management: launchd on macOS (plist provided), systemd on Linux. Config reads from `.env`.

  /home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:47
    ... driven by a dispatcher loop that reclaims stale claims ... `task_runs` give retry history with heartbeats and PIDs; crash recovery uses claim-expiry reclaim

  plimsoll side at c4616ea:
  /home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/detached.py:201
    def heartbeat_status(
  whose docstring at detached.py:204 is the one interesting phrase, "stale is never quiet":
    ``fresh`` / ``stale`` / ``missing`` - stale is never quiet.

  What is NOT ruled out by this row, and is the part worth testing separately: the watch-the-watcher probe at watcher.py:294, and the tri-state that distinguishes a run that beat and went stale from a run that never beat at all. The three reviews above record heartbeats existing; none of the passages records what happens when a heartbeat stops.
  ```

- obtained_by: python resolver printing nanobot.md:55, nanoclaw.md:83, hermes-agent.md:47 and plimsoll/detached.py:201 back untruncated from the two read-only subject trees by absolute path, plus sed over detached.py lines 195 to 215 for the docstring
- obstruction: Heartbeats and scheduled detached services are common in the review set, so the axis as stated cannot be a difference; the residue is narrow, the treatment of a stopped heartbeat and the watcher-of-the-watcher, and each needs a review citation that records the absence before it may be claimed.

## Superseded

### Hand-appending the frozen `- <ts> | <verdict> | ...` axis rows to FINDINGS.md incrementally is not possible while still calling plimsoll finding: every call rewrites FINDINGS.md whole from the DB and destroys foreign lines

- evidence:

  ```
  /home/edward/Projects/build-harness/plimsoll/findings.py:320-336

  def write_findings(conn, run_id, *, root, generated_at) -> Path:
      """Regenerate ``<root>/FINDINGS.md`` whole, under the §2 stamp discipline."""
      path = Path(root) / FINDINGS_FILENAME
      if path.exists() and parse_stamp(path.read_text(encoding="utf-8")) is None:
          raise RefusingHumanOverwrite(
              f"{path} exists without a valid provenance stamp — human-authored,"
              " read-only"
          )
      stamp = render_stamp(run_id, generated_at, regenerable=True)
      path.write_text(stamp + "\n" + render_findings_body(conn, run_id), encoding="utf-8")
      return path

  findings.py:3  "The ``finding`` table is the record; ``FINDINGS.md`` is a rendering,"

  SPEC.md:137-149 checks FINDINGS.md for rows matching:
      rows=[l for l in led if re.match(r'^- \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z \| ',l)]
      assert ts==sorted(ts),'timestamps not monotonic'
      missing=[t for t in titles if t.lower() not in '\n'.join(rows).lower()]

  No line the renderer emits at column 0 can match that regex. render_findings_body emits `### <claim>` headings, `- evidence:`, `- obtained_by: ...`, `- obstruction: ...`; evidence is indented 2 spaces inside a fenced block. So a plimsoll-recorded finding can never produce a conforming ledger row.

  $ plimsoll finding --help
  usage: plimsoll finding [-h] (--established | --ruled-out) [--claim CLAIM]
                          [--evidence EVIDENCE] [--obtained-by OBTAINED_BY]
                          [--obstruction OBSTRUCTION] [--item ITEM]
                          [--supersedes SUPERSEDES]
                          directory
  (no append-raw / passthrough option)

  Also fatal to the obvious workaround: replacing FINDINGS.md with a hand-authored file strips the provenance stamp, and write_findings then raises RefusingHumanOverwrite, which would stop all further finding recording for the run.
  ```

- obtained_by: plimsoll finding --help; located the installed package via python -c "import plimsoll"; grep -rn FINDINGS.md over /home/edward/Projects/build-harness/plimsoll/; read findings.py:320-336 and SPEC.md:137-149
- obstruction: Items #4, #5 and #6 each say to append frozen-format rows to FINDINGS.md as each axis is established; doing that incrementally is wiped by the next plimsoll finding call. The only route that satisfies both: record every axis through plimsoll finding as it lands (so the harness sees progress), then append the timestamped rows to FINDINGS.md once, after the final plimsoll finding call of the run, using the real timestamps captured when each axis was established. That append must be the last mutation of FINDINGS.md, and COMPARISON.md must be written or touched after it to keep item #9 satisfied
- superseded_by: f_1b79c01a402b
- was: ruled_out

### plimsoll's LATER.md records at least 12 distinct self-documented gaps under 8 headed sections plus 5 bulleted entries, and BLOCKED.md records one item built but never ticked, so the 3 plimsoll-gap axes the spec requires are over-supplied by plimsoll's own prose and need no inference.

- evidence:

  ```
  Headed gap sections in /home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:
  LATER.md:46: ## Memory invalidation is not built (SPEC.md §6) — the largest known gap
  LATER.md:68: ## INTERPRET and PLAN need a `Backend`, which §16 got wrong
  LATER.md:80: ## The run preamble is expensive and cannot be resumed
  LATER.md:106: ## The failure mode of this codebase is unreachable machinery, not broken machinery
  LATER.md:133: ## `lifecycle.CLAIM_TTL_S` rests on the same wrong premise the heartbeat TTL did
  LATER.md:164: ## What the spec audit found and nobody has fixed
  LATER.md:176: - **D1: the run ceiling is never set and `ceiling.alert` is never emitted.**
  LATER.md:181:   emitted, and `progress.py` contains no reference to stalls, so the
  LATER.md:202: ## A frozen verify that is wrong has no correction path

  Bulleted 1a/1b deferrals:
  LATER.md:6: - **`max_step_cost` (4× running median step cost).**
  LATER.md:12: - **Startup validation: a cost cap set below the observed median is a configuration error**
  LATER.md:17: - **Run-driver config for ladder rungs 3–4.**
  LATER.md:23: - **Config-driven git execution vectors on agent-writable repos.**
  LATER.md:34: - **`DelegateExecutor` pins no `--model`.**
  LATER.md:39: - **Lost `## Doc audit` sections are not re-rendered into BLOCKED.md.**

  LATER.md:192 also enumerates D5-D15 by name: LATER.md and BLOCKED.md have no
  writers, DEVLOG.md is written without the provenance stamp its own reader then
  refuses, the assumption table has no writer, the declared transport seam is
  unused, transport retries are counted but never surfaced, read_file hands back
  the secret the sandbox masks, no memory store, negative controls are optional,
  --resume is passed where §16 says it is not, loop.py is the god-file §11 forbids.

  /home/edward/Projects/scratch/comparison-subject-plimsoll/BLOCKED.md:10
  - **Status:** built; `scripts/smoke_live.sh` executed 2026-07-29 and exited
    **2** (preconditions unmet). Not ticked.
  ```

- obtained_by: Read of LATER.md (223 lines) and head -30 of BLOCKED.md in place by absolute path, with every quoted line number re-printed from the file by a python script
- superseded_by: f_ad7c435ee960
- was: established

### The autonomy-preset rule-out cannot be cited from reviews/coding/plandex.md at all: the passage naming the five presets exists only in data/agents/plandex.yml:34, so this axis is the exception to the rule that the per-agent review .md is the citable source

- evidence:

  ```
  AXES.md line 55 asserts that `plandex.md:39` records "Five autonomy presets (full/semi/plus/basic/none/custom)". It does not. Printed back:

  reviews/coding/plandex.md:39
    The defining "plan" concept. Two stages: **Planning** (context selection + task breakdown) and **Implementation** (code per subtask). Architect model analyzes codebase map, planner breaks into numbered subtasks, coder implements each. ...

  $ grep -rn "success check" <reviews-tree> --include=*.md --include=*.yml
    data/agents/goose.yml:36:    - Recipes - declarative task config with parameters, extensions, success checks
    comparisons/tier1-identity-cards.md:227: ...
    reviews/coding/goose.md:37: ... (the goose passage IS in the review .md, at the tail of a long line)

  $ grep -nE "auto-(continue|build|apply|exec|debug)|full/semi|basic/none" reviews/coding/plandex.md data/agents/plandex.yml
    data/agents/plandex.yml:34:    - Five autonomy presets (full/semi/plus/basic/none/custom)

  Nothing in reviews/coding/plandex.md matches. The nearest review-prose corroboration is
  reviews/coding/plandex.md:81: "Configurable autonomy levels give flexibility competitors lack."
  which records the property but not the mechanism, and so cannot carry the rule-out alone.

  Consequences for the item:
  - The citation must be `<reviews-root>/data/agents/plandex.yml:34`. That satisfies the frozen verify, which only requires a citation whose path starts with the reviews root, and it is consistent with f_2b71a8ba (data/README.md L3: the YAML files are the source of truth, the generated comparisons/ are not), but it is a departure from the .md-is-citable convention and must be stated in the row note and in COMPARISON.md rather than passed over.
  - comparisons/tier1-identity-cards.md must NOT be cited even though it carries the same text, because it is generated.
  - The parallel scare, that goose.md:37 does not record recipe success checks, was false: the clause is at the tail of a 570-character line and was hidden by a 240-character truncation in the first resolver pass. The earlier finding citing goose.md:37 stands uncorrected.
  ```

- obtained_by: grep -rn for "success check" and for the autonomy-flag alternation across reviews/*/*.md and data/agents/*.yml in the read-only reviews tree, after a resolver printed plandex.md:39 back and it did not contain the asserted text; then awk to print plandex.md:81 and plandex.yml:30-38 untruncated
- superseded_by: f_cd57579f62fe
- was: established

### The integrity sweep found the deliverable out of correspondence with the ledger: all 20 COMPARISON.md axis headings carry a decorative "N. " number and two also drifted in wording, so no heading title appears verbatim among the FINDINGS.md ledger rows and verify v_ee5c0a2fc5ee fails on all 20

- evidence:

  ```
  AssertionError: ['1. Provenance-stamped documents: an unstamped file is human-authored and read-only', '2. Agent commits carry a distinct unsigned identity and a mechanically derived subject', ... all 20 titles ...]

  Per-heading result after stripping the leading 'N. ':
  FAIL 'Provenance-stamped documents: an unstamped file is human-authored and read-only'
        ledger row title: 'Provenance-stamped generated documents; an unstamped file is human-authored and read-only'
  OK   'Agent commits carry a distinct unsigned identity and a mechanically derived subject'
  FAIL 'The harness runs the verify itself, outside the agent, and binds the result to a tree SHA'
        ledger row title: 'The harness runs the verify itself, outside the agent'
  OK   (the remaining 17, including 'Stall detection on open-ended work' which is a prefix of its longer ledger title)

  So 18 of 20 need only the number removed; axis 1 needs 'generated' restored and the colon returned to a semicolon, and axis 3 needs the trailing ', and binds the result to a tree SHA' dropped from the heading (the tree-SHA claim is already carried in that section's body at COMPARISON.md:159-160 and by the receipts.py:47 quote, so nothing is lost).

  Three prose cross-references inside COMPARISON.md navigate by these numbers and must be reworded to name the axis instead: line 283 'section 15', line 710 'section 4', line 717 'section 15'.

  Separate defect, recorded here because the sweep surfaced it but it lies outside this item's scope of COMPARISON.md: README.md:138-146 reproduces the superseded no-copies check verbatim as acceptance check 3, so a reader re-running the README will hit the same empty-run.lock false positive established in f_d20bc4fdf9b6.
  ```

- obtained_by: Ran verify v_ee5c0a2fc5ee verbatim during the PREPARE step of i_10d1d9205ada, then re-ran its title-matching arm per heading with the leading number stripped to isolate which failures are decorative numbering and which are wording drift
- superseded_by: f_491d62bb737c
- was: established

## Axis ledger

One row per established axis, in the frozen ledger format, appended as each axis was established. The canonical copy is LEDGER-ROWS.md; this section is replayed from it because FINDINGS.md above is regenerated whole by the harness on every recording.

- 2026-08-01T14:39:07Z | established-difference | Provenance-stamped generated documents; an unstamped file is human-authored and read-only | `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanobot.md:47` + `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/interpret.py:141` | The nanobot review records Dream making surgical edits to MEMORY.md, SOUL.md and USER.md with no authorship test recorded; plimsoll makes a missing provenance stamp a refusal at the write path.
- 2026-08-01T14:39:36Z | established-difference | Agent commits carry a distinct unsigned identity and a mechanically derived subject | `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:33` + `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:670` | The aider review records auto-commit with AI-generated messages and the plandex review a commit-msg model role; plimsoll derives the subject from the item id, pins a distinct harness identity and forces signing off.
- 2026-08-01T14:40:08Z | established-difference | The harness runs the verify itself, outside the agent | `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:37` + `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:174` | The aider review records lint and test failures reflected back to the LLM for up to 3 self-correction rounds; in plimsoll the verify runs harness-side and the tick is gated on a receipt bound to a tree SHA.
- 2026-08-01T14:40:37Z | established-difference | A fresh session per step with a closed payload, not one conversation compacted in place | `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/goose.md:33` + `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:163` | The goose review records auto-compaction at an 80 percent context threshold and the hermes-agent review compression at 50 percent; plimsoll steps take a fixed payload with no transcript field, though per-step freshness is conceded on the delegate path.
- 2026-08-01T14:41:12Z | established-difference | A plan frozen after validation, with growth gated on a dead-end ledger | `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:39` + `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/plan.py:758` | The plandex review records a two-stage plan with no freeze and the autogen review records re-planning as the published design; plimsoll freezes one-way and refuses a new item whose statement verbatim-matches a ruled-out claim.
- 2026-08-01T14:41:44Z | established-difference | Ruled-out results are first-class ledger entries that gate re-planning | `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/autogen.md:71` + `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/findings.py:78` | The autogen review records a progress ledger driving re-planning, so a ledger is prior art; what it does not record is a dead-end record, and plimsoll refuses a ruled-out finding that carries no obstruction and reads the ledger back before the frontier grows.
- 2026-08-01T14:48:49Z | ruled-out | An explicit item state machine with claim expiry and append-only retry history | `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:47` + `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/queue.py:53` | hermes-agent already does it: its review records a durable SQLite work queue flowing triage to done, with task_runs retry history, claim-expiry reclaim and a failure_limit auto-block; plimsoll's own `/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:341` heads the section "Item states, adopted from [Hermes]".
- 2026-08-01T14:49:11Z | ruled-out | Secrets made structurally unreachable by shadow-mounting .env to /dev/null | `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanoclaw.md:103` + `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/safety.py:104` | nanoclaw already does it: its review records .env shadow-mounted to /dev/null inside per-agent Docker isolation, and `/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:945` credits [NanoClaw] by name. Ruled out on the mechanism only; the separate sandbox-by-default question is not settled by this row.
- 2026-08-01T14:49:32Z | ruled-out | Autonomy as independently configurable flags bundled into named presets | `/home/edward/Projects/scratch/comparison-subject-reviews/data/agents/plandex.yml:34` + `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/presets.py:52` | plandex already does it, with five autonomy presets recorded at its pinned commit against plimsoll's five independent booleans, and `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/presets.py:3` credits [Plandex] in a code comment; cline is a second instance at `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/cline.md:49`. Cited from the reviews-tree YAML because no line of reviews/coding/plandex.md carries the passage.
- 2026-08-01T14:49:50Z | ruled-out | Declarative success checks gating task completion | `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/goose.md:37` + `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/receipts.py:174` | goose already does it: its review records recipes carrying declarative success checks, and plimsoll's own `/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:1206` heads "Receipt-gated completion is not novel, two prior implementations". Ruled out in the general form only; a receipt bound to a worktree SHA and a paired negative control are not covered by this row.
- 2026-08-01T14:50:16Z | ruled-out | Checkpointing, resume and rewind of workspace state | `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/cline.md:33` + `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/lifecycle.py:402` | cline already does it, with shadow Git repos snapshotting the workspace at each step for diff, compare and restore; langgraph at `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/langgraph.md:33` and plandex at `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/plandex.md:35` are further instances, and `/home/edward/Projects/scratch/comparison-subject-plimsoll/SPEC.md:981` records the cline design as noted and not adopted. plimsoll is the thinner side here: one commit per item, not one snapshot per step.
- 2026-08-01T14:50:40Z | ruled-out | Typed and structured validation at the seams | `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/pydantic-ai.md:71` + `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/turn.py:35` | pydantic-ai already does it, and more strongly: its review records agent dependency and output types lifted into the type system rather than validated at runtime, with microsoft-agent-framework a second instance at `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/microsoft-agent-framework.md:49`. The narrower survivor, refusing a specification with no falsifiable criterion at `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/interpret.py:137`, is not covered by this row.
- 2026-08-01T14:51:00Z | ruled-out | Enforced iteration and cost budgets on a long-running loop | `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/swe-agent.md:25` + `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/bounds.py:238` | swe-agent already does it, with per-instance, total and call limits and thread-safe global stats; hermes-agent is a second instance at `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:45` with a 90-iteration budget. plimsoll is behind here, not ahead: `/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:176` records that the run ceiling is never set and ceiling.alert is never emitted.
- 2026-08-01T14:51:19Z | ruled-out | Detached operation with a heartbeat and a scheduled service | `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanobot.md:55` + `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/detached.py:201` | nanobot already does it, with a HeartbeatService for periodic wake-ups and a CronService for persistent jobs; nanoclaw at `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nanoclaw.md:83` and hermes-agent at `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:47` are further instances. Not covered by this row: the stale-is-never-quiet tri-state and the watch-the-watcher probe at `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/watcher.py:294`.
- 2026-08-01T14:53:16Z | ruled-out | Stall detection on open-ended work, noticing that iterations are producing no progress | `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/autogen.md:71` + `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/stall.py:55` | autogen already does it: its review records the Magentic-One orchestrator introducing progress-ledger-based planning with stall detection and re-planning, and microsoft-agent-framework carries it forward at `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/microsoft-agent-framework.md:37`. Recorded as f_f9b6889988b9 while settling the established-difference axes; the row is written here so the result is not lost between the two columns.
- 2026-08-01T14:57:39Z | plimsoll-gap | A persistent memory store, and invalidation of what it holds | `/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:46` + `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/hermes-agent.md:41` | plimsoll has neither: no plimsoll/memory.py among its 34 modules, and its own LATER.md calls this the largest known gap. The hermes-agent review records a three-layer model with 8 pluggable memory providers, memu.md:3 records a memory framework as the entire product, and crewai.md:33 records recency decay and consolidation. None of the three records the probe-per-entry invalidation plimsoll specified in SPEC.md section 6, so plimsoll is behind on the store and nobody has built its invalidation.
- 2026-08-01T14:58:07Z | plimsoll-gap | Provider and model breadth | `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/executor.py:165` + `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/general-purpose/nullclaw.md:3` | plimsoll pins one model alias on one delegate route with no provider registry, against the nullclaw review recording 50+ providers in a 678KB binary, cline.md:3 recording 46 and goose.md:25 recording 25+ with a canonical model registry. nullclaw is the sharpest instance because it is the smallest project in the set, so plimsoll cannot attribute its single route to size; the constraint is deliberate and stated at SPEC.md:1288, which explains the gap without closing it.
- 2026-08-01T14:58:31Z | plimsoll-gap | A tool-extension ecosystem over an open protocol | `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:271` + `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/goose.md:71` | plimsoll grants two tools from a hardcoded three-entry STEP_TOOLS dict and has zero MCP references across its 34 modules, so a third tool means editing the dict. The goose review records an MCP-first architecture with 70+ extensions over an open protocol and gbrain.md:3 records a product exposed as an MCP server, the client and server halves of an ecosystem plimsoll joins on neither side. The comment above STEP_TOOLS justifies withholding tools at COMMIT, not the absence of an extension path at PREPARE or EXECUTE.
- 2026-08-01T14:58:59Z | plimsoll-gap | Structural code context: a repo map that selects what the model sees | `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/loop.py:163` + `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/coding/aider.md:71` | Nothing in plimsoll indexes the repository: zero tree-sitter, repo-map, PageRank or ctags references across 34 modules, and a step receives a three-field payload whose repo orientation is prose in a carry string. The aider review records a tree-sitter plus PageRank repo map selecting the most relevant symbols for the prompt, and plandex.md:35 a tree-sitter project map, though plandex is the corpus stalest snapshot at 2025-10-03. This is the reverse face of the closed-payload difference recorded at 14:40:37Z.
- 2026-08-01T14:59:31Z | plimsoll-gap | The stall signal never reaches the progress rendering | `/home/edward/Projects/scratch/comparison-subject-plimsoll/LATER.md:180` + `/home/edward/Projects/scratch/comparison-subject-reviews/reviews/frameworks/microsoft-agent-framework.md:41` | progress.py carries zero stall references, so the surface an operator watches during a run is stall-blind, and LATER.md:189 records the per-item dollar cap was removed on the grounds that stall detection covers the runaway case. But LATER.md:182 overstates its own gap: `/home/edward/Projects/scratch/comparison-subject-plimsoll/plimsoll/watcher.py:167` does alert on stall.detected, so the operator window is not identical to a healthy run. The microsoft-agent-framework review records DevUI as one operator surface carrying the signal, against plimsoll's two of which one is unwired.
