"""Toolchain preflight (SPEC.md §8, core-plan 1b-6).

Probe the binaries an item's ``verify`` commands need *before* the item runs:
a missing one parks the item at exit 2 — blocked, never a pass — and spends
zero executor steps. Four of six benchmarked images had no Python and two
then declared correctness from static reading; this repo demonstrates the
hazard itself (``python`` is absent from PATH, only ``.venv/bin/python``
exists).

The parse is deliberately **fail-open**: a command we cannot classify yields
no requirement, because the verify run will discover the truth itself. A
false "missing" that parks a runnable verify is the worse error — the
preflight only parks on a *definite* miss.

That rule was stated here and then broken. A real run planned its first
verify as ``python - <<'PY' … PY``; the parser walked into the heredoc body,
read the Python as shell, and invented twenty requirements out of
expressions (``s.list``, ``act,dn,al``, ``OK store checks=7``). None resolve,
so it parked the item — and ten of eleven items depended on it. "Definite"
had been measured on the wrong thing: it is definite that no binary named
``s.list`` exists, but ``s.list`` was never a requirement. Confidence about
*resolution* is not confidence about the *parse*, so the parse now has to
answer for itself twice — heredoc bodies are removed before lexing, and a
head that cannot be a command name discredits every head from that same
command.

Run ``r_477a648231c4`` broke it again, and differently. Six items
parked instantly on ``command -v chk`` where ``chk`` is a shell function the
same verify defines: ``chk() { … cmp … }; chk -l; chk -w``. Nothing was
misparsed. ``chk`` really is a command head, and every earlier fix was about a
string that was never shell, so none of them could have helped. The wrong step
was the one after the parse: **a head is not a binary**. It is a name, and the
shell resolves a name against the functions the command itself defines before
it looks at ``PATH`` at all. So a definite miss now means two things rather
than one: nothing on ``PATH`` answers to the name, *and* nothing in the command
string defines it. A name the string defines can never be discharged either,
which is what made this failure terminal: no binary called ``chk`` can be
installed to satisfy ``command -v chk``.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
from collections.abc import Iterable, Mapping
from pathlib import Path

from plimsoll import safety

# Tokens after which the next word is a command head again.
_CONNECTORS = frozenset({"&&", "||", "|", ";", "&", "(", ";;", "|&"})

# Keywords transparent to head position: `if command -v x; then` — the word
# after `if` is a command head.
#
# ``function`` is here for the same reason and it is load-bearing twice over:
# without it, ``function chk { … }`` surfaces *``function``* as a requirement,
# and with it the name that follows reaches head position where
# ``_defined_functions`` can claim it.
_ARMING_KEYWORDS = frozenset(
    {"if", "then", "elif", "else", "do", "while", "until", "!", "{", "function"}
)

# Keywords after which the following words are NOT commands (`for i in ...`,
# `case $x in ...`) — stop looking for a head until a connector re-arms.
_DISARMING_KEYWORDS = frozenset({"for", "case", "in", "fi", "done", "esac", "}"})

# Shell builtins/keywords that satisfy the head slot without needing a
# binary on PATH. `command`/`exec`/`eval` wrappers are here too — resolving
# what they ultimately run is guesswork, and guesswork fails open.
_BUILTINS = frozenset(
    {
        "test",
        "[",
        "[[",
        "cd",
        "echo",
        "printf",
        "true",
        "false",
        "exit",
        "return",
        "command",
        "builtin",
        "exec",
        "eval",
        ".",
        "source",
        "set",
        "unset",
        "export",
        "local",
        "declare",
        "readonly",
        "read",
        "shift",
        "trap",
        "wait",
        "umask",
        "ulimit",
        "pwd",
        "break",
        "continue",
        ":",
        "type",
        "hash",
        "alias",
        "unalias",
        "jobs",
        "kill",
        "getopts",
    }
)

_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

# A head containing any of these needs expansion to resolve — unclassifiable,
# so it yields no requirement (fail open).
_UNRESOLVABLE = frozenset("$`*?~")

# `<<WORD`, `<<'WORD'`, `<<"WORD"`, `<<-WORD` — a redirection whose operand is
# a *delimiter*, not a filename, and whose body is not shell at all. The
# lookarounds exclude `<<<` (a here-string: one line, no body) and the second
# half of a `<<<` seen from the middle.
_HEREDOC = re.compile(
    r"(?<!<)<<(?!<)(-?)\s*(?:'([^']*)'|\"([^\"]*)\"|([A-Za-z_][A-Za-z0-9_]*))"
)

# What a command name can look like. Deliberately generous — letters, digits,
# and the punctuation that really does appear in binary names and paths — so
# that rejecting one is strong evidence we are not reading shell.
_PLAUSIBLE_NAME = re.compile(r"^[A-Za-z0-9._+@:/-]+$")


def _strip_arithmetic(command: str) -> str:
    """Remove ``$((...))`` spans, whose contents are arithmetic, not commands.

    ``n=$((n+1))`` parked a real item. ``shlex`` splits the ``$`` away from
    the ``((``, and ``(`` is a connector, so ``n+1`` arrived in command
    position and looked like a binary nobody has. The ``$``-in-head check
    could not save it because the ``$`` was in a different token by then.

    Same lesson as the heredoc: the fix is to stop lexing the construct as
    shell, not to add another filter downstream. Command substitution
    ``$(...)`` is deliberately left alone — its contents *are* commands, and
    a binary needed inside one is genuinely needed.
    """
    out: list[str] = []
    index = 0
    while index < len(command):
        if command.startswith("$((", index):
            depth = 0
            scan = index + 1  # start at the first '(' of the pair
            while scan < len(command):
                if command[scan] == "(":
                    depth += 1
                elif command[scan] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                scan += 1
            if depth == 0:
                # Replace with a placeholder word so `x=$((..))` stays an
                # env-assignment rather than becoming a bare `x=`.
                out.append("0")
                index = scan + 1
                continue
        out.append(command[index])
        index += 1
    return "".join(out)


def _strip_heredocs(command: str) -> str:
    """Drop heredoc bodies, keeping the lines that are actually shell.

    A heredoc body is arbitrary text — Python, JSON, SQL — and lexing it as
    shell is how twenty command names got invented from one verify. Removing
    it before the lexer sees it is the only reading that is right rather than
    merely safe: the body was never in command position to begin with.

    An unterminated heredoc consumes the rest of the input. That direction is
    the fail-open one: it can only cost us requirements, never invent them.
    """
    lines = command.split("\n")
    kept: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        kept.append(line)
        index += 1
        for match in _HEREDOC.finditer(line):
            dash = match.group(1) == "-"
            word = match.group(2) or match.group(3) or match.group(4)
            while index < len(lines):
                body = lines[index]
                index += 1
                # `<<-` strips leading tabs from the terminator; plain `<<`
                # requires the delimiter alone on its line.
                if (body.lstrip("\t") if dash else body).rstrip() == word:
                    break
    return "\n".join(kept)


def required_binaries(command: str) -> tuple[str, ...]:
    """Best-effort static parse of a shell command for its head binaries.

    Heads are the first word and any word following a connector
    (``&&`` ``||`` ``|`` ``;`` ``&`` ``(``) or a newline. Env-assignment
    prefixes, builtins, keywords, flags and redirect targets are skipped.
    Heredoc bodies are removed first — they are not shell. Anything
    unparseable — unbalanced quotes, expansion in head position, a head that
    cannot be a command name — yields nothing rather than a guess.

    A name the command *defines* is not a requirement, however often it is
    then called: ``chk() { … }; chk -l`` needs whatever the body needs and
    needs nothing called ``chk``. The definitions are subtracted last, over
    the whole string rather than per line, because that is the scope a shell
    gives them, and because a function defined on line one is called on line
    nine. Subtraction also silences a real binary of the same name, which is
    correct: the function shadows it for the length of this command.
    """
    command = _strip_arithmetic(_strip_heredocs(command))
    # A newline separates commands exactly as `;` does, but `shlex` in
    # whitespace_split mode hands back plain whitespace, so the word after one
    # never regained head position. Nothing multi-line reached this parser
    # until heredocs did. Continuations are rejoined first: `foo \` + newline
    # is one command, not two.
    heads: list[str] = []
    defined: set[str] = set()
    for line in _unquoted_lines(re.sub(r"\\\n", " ", command)):
        line_heads, line_defined = _heads_in_line(line)
        heads.extend(line_heads)
        defined.update(line_defined)
    # One head that cannot be a command name condemns all of them. It is
    # evidence about the *parse*, not about that head: if this string yielded
    # `OK store checks=7` we were not reading shell, so `alpha` from the same
    # string is not a requirement either — it is another fragment of whatever
    # we misread. Second layer, not the fix: it narrows the blast radius of a
    # misparse the heredoc rule does not already prevent, and on its own it
    # would not have saved the run that motivated it (eight of that verify's
    # twenty inventions were perfectly plausible names).
    if any(not _PLAUSIBLE_NAME.match(head) for head in (*heads, *defined)):
        return ()
    return tuple(name for name in dict.fromkeys(heads) if name not in defined)


def _unquoted_lines(command: str) -> list[str]:
    """Split on the newlines a shell would see, and not on the others.

    A newline inside `'...'` or `"..."` is data, not a separator. Splitting on
    it tears the quoted argument in half and hands each half to `shlex` with no
    quote context, so the remains of somebody's program get read as shell.

    This blocked item #7 of run `r_6323a6e98c87` on 2026-08-01. The verify was
    an ordinary `python -c '...'` whose program spanned five lines, and the
    parse claimed the item required binaries named `p`, `not` and `p+:+n` —
    fragments of `for p,n in cites:` and `bad.append(p+":"+n)`. The item was
    built correctly and parked anyway.

    Fourth instance of this function inventing requirements from a string that
    was never shell, and the second layer below did not catch it: `+` and `:`
    are legal in a command name (`g++`), so `p+:+n` reads as plausible. That
    layer was always a blast-radius limiter rather than a fix, and this is the
    fix for this case.
    """
    lines: list[str] = []
    current: list[str] = []
    quote: str | None = None
    escaped = False
    for ch in command:
        if escaped:
            current.append(ch)
            escaped = False
            continue
        # A backslash escapes inside double quotes and outside quotes; inside
        # single quotes it is an ordinary character, which is why `'\n'` in a
        # python program must not be read as an escape here.
        if ch == "\\" and quote != "'":
            current.append(ch)
            escaped = True
            continue
        if quote is None and ch in "'\"":
            quote = ch
        elif ch == quote:
            quote = None
        if ch == "\n" and quote is None:
            lines.append("".join(current))
            current = []
            continue
        current.append(ch)
    lines.append("".join(current))
    return lines


def _is_definition_at(tokens: list[str], index: int) -> bool:
    """Do the tokens at ``index`` open a function body, i.e. ``name ()``?

    ``shlex`` runs adjacent punctuation together, so ``chk()`` and ``chk ()``
    both arrive as one ``()`` token, while ``chk ( )`` arrives as two. Both
    shapes are accepted because both are the same definition, and a shape we
    failed to recognise costs an item: the name would be demanded as a binary
    that cannot exist.
    """
    if tokens[index] == "()":
        return True
    return tokens[index] == "(" and index + 1 < len(tokens) and tokens[index + 1] == ")"


def _heads_in_line(command: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """One newline-free stretch of shell: its head names, and the ones it defines.

    Two lists rather than one filtered list, because the caller subtracts over
    the whole command and a function may be defined on any line before the
    line that calls it.
    """
    lex = shlex.shlex(command, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    try:
        tokens = list(lex)
    except ValueError:
        return (), ()

    heads: list[str] = []
    defined: list[str] = []
    expect_head = True
    skip_next = False  # the word after `>` / `<` is a filename, never a head
    after_function = False  # the word after `function` is a name, not a call
    for index, token in enumerate(tokens):
        if token and all(ch in lex.punctuation_chars for ch in token):
            # `name ()`: the word before this is being defined, not run. Take
            # it back out of `heads` and re-arm, because what follows the `{`
            # is the body and its first word is a command head like any other.
            if (
                index > 0
                and _is_definition_at(tokens, index)
                and heads
                and heads[-1] == tokens[index - 1]
            ):
                defined.append(heads.pop())
                expect_head = True
                skip_next = False
                after_function = False
                continue
            if "<" in token or ">" in token:
                skip_next = True
            elif token in _CONNECTORS:
                expect_head = True
                skip_next = False
            continue
        if skip_next:
            skip_next = False
            continue
        if not expect_head:
            continue
        # `function chk { … }`, bash's other spelling, where no `()` follows.
        # The name is claimed here and the body is still a body, so head
        # position survives into it.
        if after_function:
            after_function = False
            defined.append(token)
            continue
        # Keywords matter only in head position: `echo done` is a plain word,
        # `for i in x` must not surface `i` as a requirement.
        if token in _ARMING_KEYWORDS:
            after_function = token == "function"
            continue  # transparent — still expecting the head
        if token in _DISARMING_KEYWORDS:
            expect_head = False
            continue
        if _ENV_ASSIGNMENT.match(token):
            continue  # NAME=value prefix — still expecting the head
        expect_head = False
        if token in _BUILTINS or token.startswith("-"):
            continue
        if any(ch in _UNRESOLVABLE for ch in token):
            continue
        heads.append(token)
    return tuple(heads), tuple(defined)


def missing_binaries(
    commands: Iterable[str],
    root: Path,
    env: Mapping[str, str] | None = None,
) -> tuple[str, ...]:
    """Deduplicated, ordered missing set across all of an item's commands.

    ``env`` defaults to :func:`safety.agent_env` so the probe answers for the
    SAME environment the verify will execute in — probing the operator's
    PATH would lie. Names without ``/`` resolve via that PATH; names with
    ``/`` resolve relative to ``root`` and must be executable files.
    """
    if env is None:
        env = safety.agent_env()
    path = env.get("PATH", "")
    root = Path(root)
    missing: list[str] = []
    seen: set[str] = set()
    for command in commands:
        for name in required_binaries(command):
            if name in seen:
                continue
            seen.add(name)
            if "/" in name:
                target = Path(name) if os.path.isabs(name) else root / name
                present = target.is_file() and os.access(target, os.X_OK)
            else:
                present = shutil.which(name, path=path) is not None
            if not present:
                missing.append(name)
    return tuple(missing)


def missing_path_binaries(
    commands: Iterable[str],
    env: Mapping[str, str] | None = None,
) -> tuple[str, ...]:
    """The same probe, restricted to names ``PATH`` answers for.

    This is the half of :func:`missing_binaries` that is safe to ask **at
    freeze**, and the restriction is the whole point of having a second
    function. A bare name is a claim about the machine, and the machine does
    not change between freeze and the item's turn. A name containing ``/`` is
    a claim about a path inside the tree, and the tree very much does change:
    a verify naming ``./scripts/render.sh`` is describing a file an earlier
    item is going to write, absent at freeze and present by the time it runs.
    Judging those at freeze would refuse a good checklist for the crime of
    building something, which is the exact class of error this module keeps
    committing from the other direction.
    """
    if env is None:
        env = safety.agent_env()
    path = env.get("PATH", "")
    missing: list[str] = []
    seen: set[str] = set()
    for command in commands:
        for name in required_binaries(command):
            if "/" in name or name in seen:
                continue
            seen.add(name)
            if shutil.which(name, path=path) is None:
                missing.append(name)
    return tuple(missing)


def discharge_command(missing: Iterable[str]) -> str:
    """The probe whose exit 0 is exactly what unblocks the parked item."""
    return " && ".join(
        f"test -x {shlex.quote(name)}" if "/" in name else f"command -v {shlex.quote(name)}"
        for name in missing
    )
