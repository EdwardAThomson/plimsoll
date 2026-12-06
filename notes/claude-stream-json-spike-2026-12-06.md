# What `claude -p --output-format stream-json` actually emits

Spike, 2026-12-06. `plimsoll/supervise.py` is built on what is written here,
and every claim below was observed by running the real CLI, not read from
documentation. Where something was not observed it says so.

- CLI: `claude --version` gives `2.1.333 (Claude Code)`.
- Eight invocations, all `--model haiku` (served as `claude-haiku-5-5`), all in
  a scratch directory under `/tmp`, none in a repository. The seven that ran to
  a `result` reported `total_cost_usd` between 0.0004 and 0.0074; the sum is
  about 0.03 USD as the CLI prices it (the account is a subscription,
  `apiKeySource: "none"`, so the figure is notional).
- Each capture was taken by a small runner that stamps every stdout line with
  the seconds since the process started. Times below are those stamps.

The flags, from `claude --help` and from running them:

```
claude -p --output-format stream-json --verbose \
       --permission-mode bypassPermissions --model haiku [--include-partial-messages]
```

`--verbose` is required with `stream-json` in print mode. `--help` documents
`--include-partial-messages` as "only works with --print and
--output-format=stream-json". `--resume <id>` and `--session-id <uuid>` both
exist; only `--resume` is used here.

## The event types seen

One JSON object per line. Across the eight captures:

| `type` | `subtype` / inner type | what it is |
| --- | --- | --- |
| `system` | `hook_started`, `hook_response` | the operator's own SessionStart hook; first lines of a fresh session |
| `system` | `init` | `session_id`, `model`, `cwd`, tools, `permissionMode`. The session id is known from here, about 1.1 to 1.8 s in |
| `system` | `status`, `thinking_tokens` | housekeeping between turns |
| `system` | `task_started`, `task_progress`, `task_updated`, `task_notification`, `background_tasks_changed` | a tool command that has run for about 3 s, a background job, or a subagent |
| `rate_limit_event` | | after each model reply |
| `assistant` | | one per **content block** of a model message: `message.id`, `message.model`, `message.content` (one block), `message.usage`, `parent_tool_use_id` |
| `user` | | tool results: `message.content[].type == "tool_result"` with `tool_use_id` |
| `stream_event` | `message_start`, `content_block_start`, `content_block_delta`, `content_block_stop`, `message_delta`, `message_stop` | only with `--include-partial-messages` |
| `result` | `success` | the closing report; see below |

## Where a tool call starts and ends (capture s1)

Prompt: run `sleep 2 && echo done` once, reply OK.

```
3 {"type":"assistant","message":{"id":"msg_011Chk...","model":"claude-haiku-5-5",
   "content":[{"type":"tool_use","id":"toolu_017xk...","name":"Bash",
               "input":{"command":"sleep 2 && echo done","description":"..."}}],
   "usage":{"input_tokens":2,"cache_creation_input_tokens":19490,
            "cache_read_input_tokens":11837,"output_tokens":20,...}},
   "parent_tool_use_id":null,"session_id":"8e72738a-...","timestamp":"...:51.300Z"}
5 {"type":"user","message":{"role":"user","content":[{"tool_use_id":"toolu_017xk...",
   "type":"tool_result","content":"done","is_error":false}]},
   "parent_tool_use_id":null,"timestamp":"...:53.431Z",
   "tool_use_result":{"stdout":"done","stderr":"","interrupted":false,...}}
```

A call starts at the `assistant` event carrying its `tool_use` block and ends
at the `user` event carrying a `tool_result` with the same id. **Nothing is
emitted in between for a foreground command.** In s3 a 12 s command produced
one `task_started` 3 s in and then nothing for 9 s:

```
 2.89  rate_limit_event
 5.98  system  task_started
14.98  system  task_notification
15.00  user    tool_result
```

So a stream that is silent while a tool call is in flight is normal, and
silence alone cannot tell a wedged command from a slow one. The tool call's
own age can, and it does not depend on how busy the process tree is.

## Where usage, model and cost appear

**Per message, and at the end, and they do not agree without partial
messages.** The `assistant` event repeats the usage as it stood when the
message *started*, so its `output_tokens` is a floor. s1, summing the two
assistant events against the result:

| | input | cache creation | cache read | output |
| --- | --- | --- | --- | --- |
| assistant events, summed | 4 | 19610 | 43164 | 24 |
| `result.usage` | 4 | 19610 | 43164 | 94 |

The input side matches exactly; the output side is 24 against 94.

With `--include-partial-messages` (s3) each message also gets a
`message_start` (the same opening usage) and a `message_delta` carrying the
final usage for that message:

```
 2.73  stream_event  message_start  {"input_tokens":2,"cache_creation_input_tokens":16714,
                                     "cache_read_input_tokens":14617,"output_tokens":20,...}
 2.86  assistant     blocks=tool_use:Bash  in=2 cc=16714 cr=14617 out=20
 2.89  stream_event  message_delta  {"input_tokens":2,...,"output_tokens":89,...}
15.80  stream_event  message_start  {... "output_tokens":6 ...}
16.02  assistant     blocks=text    in=2 cc=119 cr=31331 out=6
16.02  stream_event  message_delta  {... "output_tokens":45 ...}
16.03  result        in=4 cc=16833 cr=45948 out=134 cost=0.00389348 turns=2
```

89 + 45 = 134, which is the result's figure. So with partial messages the
per-message sum is exact for every message that reached its `message_delta`,
and a floor only for a message that was cut off mid-generation. That is why
the executor passes the flag. It also gives a sign of life during a long
generation: without it a model writing one large tool call emits nothing until
the block is complete.

One message can arrive as several `assistant` events (s2: a `text` block at
2.87 and a `tool_use` block at 3.08, same `message.id`, same usage), so usage
has to be kept per message id and not added per event. In these captures every
`assistant` event of a message arrived before that message's `message_delta`.
The parser does not rely on the order: a late `assistant` event cannot
overwrite a count a `message_delta` has settled.

**Model**: `system/init.model`, and `message.model` on every assistant event.
**Cost**: only in the `result` (`total_cost_usd`, and per model in
`modelUsage.<id>.costUSD`). Nothing in the stream prices a message, so a
session that is cut off has tokens and no cost.

## The `result` event, and that there can be more than one (s4, s5)

The `result` event has the fields the `--output-format json` report has:
`result`, `session_id`, `num_turns`, `usage`, `modelUsage`, `total_cost_usd`,
`is_error`, `subtype`, plus `terminal_reason`, `result_index` and
`model_usage_since_last_result`.

Prompt for s4: start `sleep 8; echo bg-done` with `run_in_background`, reply
`FIRST`, do nothing else.

```
 3.11  assistant  blocks=tool_use:Bash
 3.22  user       tool_result
 4.01  result     in=4 cc=17039 cr=45966 out=158 cost=0.00394686 turns=2 result='FIRST'
11.21  system     task_notification
11.27  system     init
12.21  assistant  blocks=text  in=4 cc=391 cr=31656 out=3
12.22  result     in=4 cc=391 cr=31656 out=24 cost=0.00435402 turns=1
                  result='The background command finished with exit code 0 and printed...'
```

The process **did not exit at its first result**. It stayed alive until the
background job ended, the model was woken by the notification, and a second
`result` was printed. Reading the two:

| | result 0 | result 1 |
| --- | --- | --- |
| `usage` (output tokens) | 158 | 24 |
| `num_turns` | 2 | 1 |
| `modelUsage` output tokens | 158 | 182 |
| `total_cost_usd` | 0.00394686 | 0.00435402 |
| `model_usage_since_last_result` output | 158 | 24 |

`usage` and `num_turns` cover the turns **since the previous result**;
`modelUsage` and `total_cost_usd` are **cumulative**.

s5 is the same prompt under `--output-format json`: one object on stdout, and
it is the *last* result (`"result_index": 1`, `"num_turns": 1`, `"result":
"Background command finished (exit 0, output `bg-done`)."`).

Two consequences for the harness, neither of them new with streaming:

- The step's text has always been the last result's, which in this case is a
  remark about a background job and not the agent's closing note. The stream
  transport keeps that behaviour so nothing changes under it; whether the
  first result would be the better note is left for the owner (see the report
  this work was delivered with).
- The json transport took its tokens from that last result's `usage`, so a
  session that left a background job behind under-reported its tokens (24 of
  182 output tokens here) while reporting the full cost. The stream transport
  sums `usage` across results.

## What is on stdout when the process is terminated (s2, s6)

**SIGTERM** (s2), sent at 14.0 s to a session that had already printed a
result and was waiting on a background `sleep 45`:

```
 6.65  result  ... result='OK. The foreground run was blocked by the harness, so I ran ...'
14.02  system  task_notification
14.02  system  task_updated
14.02  system  background_tasks_changed
exit 143 after 14.7s; stderr: ''
```

It exited 0.7 s later with status 143, emitted three housekeeping events on
the way, and its background job was gone (`pgrep -af 'sleep 45'` found
nothing). It printed no further `result`.

(An aside from the same capture: the CLI refused the foreground `sleep 45`
itself, with `Blocked: sleep 45 followed by: echo done. To wait for a
condition, use Monitor ...`, and the model backgrounded it. That is a rule
about `sleep`, not a general bound on foreground commands; s6's 90 s python
sleep ran in the foreground.)

**SIGKILL** (s6), sent at 12.0 s during a foreground tool call
(`python3 -c "import time; time.sleep(90)"`, asked for with a 120 s timeout):

```
 1.11  system        init
 2.05  stream_event  message_start  {... "output_tokens":17 ...}
 2.32  assistant     blocks=tool_use:Write
 2.35  user          tool_result
 2.66  assistant     blocks=tool_use:Bash
 2.67  stream_event  message_delta  {... "output_tokens":220 ...}
 2.68  rate_limit_event
 5.76  system        task_started
exit -9 after 12.0s; stderr: ''
```

stdout simply ends: every line written before the kill is complete and
parseable, the last is the `task_started` at 5.76, and there is no `result`.
What was recoverable from it: the session id, the model, the message's final
usage (220 output tokens, from its `message_delta`), and that a `Bash` call
with a known command was in flight and had been for 9.3 s. The file the
`Write` call made was on disk.

## A killed session's tool command outlives it (s6)

After that SIGKILL:

```
$ pgrep -g <the CLI's process group>          # nothing
$ ps -o pid,ppid,pgid,sid,stat,cmd -p 1124017,1124018
    PID    PPID    PGID     SID STAT CMD
1124017    1627 1124017 1124017 Ss   /bin/bash -c source .../shell-snapshots/... && eval 'python3 -c ...'
1124018 1124017 1124018 1124017 S    python3 -c import time; time.sleep(90)
```

The tool's shell is a **session leader of its own session**, its child has its
own process group again, and both were alive, reparented to pid 1627 (the
user's `systemd`). So the CLI starts a tool command with `setsid` or the
equivalent, and neither killing the CLI, nor killing its process group, nor
killing its session reaches the command. This is the orphaned test sweep of
run `r_21c46b3f3730`, reproduced. It is why `supervise.reap_tree` kills by
tree membership recorded while the tree was intact, and not by group.

(Both processes were then killed by hand: they were this spike's own.)

## A killed session can be resumed (s7)

```
claude -p --output-format stream-json --verbose ... --resume 4e8d0a0e-df26-40f0-ba96-c9ff48b9973e
```

with the prompt "You were interrupted. Without running any tool, answer in two
short sentences: what was the last tool call you made, and did you receive its
result?", against the session SIGKILLed in s6:

```
0.34  system     init
1.57  assistant  blocks=text  in=2 cc=459 cr=29572 out=8
1.59  result     ... turns=1 cost=0.00042722
result: The last tool call was the Bash run of `python3 -c "import time; time.sleep(90)"`
        with a 120000 ms timeout. I did not receive its result: the session ended before
        it was recorded, so I don't know whether the sleep completed.
session_id: 4e8d0a0e-df26-40f0-ba96-c9ff48b9973e
```

The transcript survived the kill up to and including the unanswered tool call,
the session id is unchanged, and the model knows the call never returned. This
is what lets a stopped PREPARE's session be continued by EXECUTE, and it is
the evidence the design for continuing across attempts (`docs/LATER.md`) rests
on.

## Subagents (s8)

Prompt: use the Agent tool to have a subagent run a 6 s python sleep.

```
 3.77  assistant  blocks=tool_use:Agent                      parent=null
 3.78  system     task_started
 4.97  system     task_progress
 4.98  assistant  blocks=tool_use:Bash  in=2 cc=22475 cr=0   parent=<the Agent call>
 8.06  system     task_started
11.07  user       tool_result                                parent=<the Agent call>
12.12  user       tool_result (the Agent call's own)         parent=null
13.10  result     in=4 cc=17292 cr=45985 out=250 cost=0.00742455 turns=2
```

- The tool is named `Agent` in this version (the init event's tool table also
  lists `Task`).
- A subagent's `assistant` and `user` events are forwarded, with
  `parent_tool_use_id` set to the hand-off call's id. Its partial
  `stream_event`s were not.
- The subagent's tokens (22475 cache creation) are **not** in the result's
  `usage` (17292), though its cost is in `total_cost_usd`. So a partial sum
  that wants to be comparable with a finished step's `usage` leaves messages
  with a parent out, and the harness's token counts exclude subagents on both
  paths, as they always have.

## What this did not test

- A run longer than a minute, a model other than haiku, or a session that
  compacts. The event types above are what eight short sessions emitted;
  `supervise.StreamState` treats any line it does not recognise as a sign of
  life and nothing more, so an unseen type cannot break it, only fail to
  inform it.
- API retries and rate-limit waits. Whether the CLI emits an event while it
  backs off was not observed; if it does not, a long backoff is a quiet
  stretch and raises the silence alert, which is the alert an operator would
  want there anyway.
- What SIGTERM does to a *foreground* tool command. s2's SIGTERM arrived with
  only a background job running. The harness does not rely on the answer: it
  kills the tree itself.
- `--include-partial-messages` at volume. A long opus session will emit many
  thousands of delta lines; they are read and dropped one at a time and only
  the first 64 KiB of stdout is kept.
