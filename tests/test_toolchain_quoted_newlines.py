"""A newline inside quotes is data, not a command separator.

`required_binaries` split its input on every newline before lexing it, which
tore quoted arguments in half and handed the pieces to `shlex` with no quote
context. A `python -c '...'` whose program spans several lines is not unusual
in a verify, and the parse read the program's own source as shell.

On 2026-08-01 this parked item #7 of run `r_6323a6e98c87`: the item was built,
its five verify commands were ordinary multi-line python one-liners, and the
harness refused to run any of them because it believed the machine was missing
binaries called `p`, `not` and `p+:+n`. Those are fragments of `for p,n in
cites:` and `bad.append(p+":"+n)`.

Fourth instance of this function inventing requirements. The other three are in
`LATER.md` under "The failure mode of this codebase is unreachable machinery",
which is the same story from the other end: the unit tests passed every time,
because they tested the parser against strings the tests chose.

The controls below matter more than the positive case. Returning `()` for
everything would satisfy "no invented binaries" perfectly and silently disable
the preflight this module exists to provide, so the shape of the test is: the
real heads must still be found, and only the invented ones must go.
"""

from __future__ import annotations

from plimsoll.toolchain import required_binaries

# The verify that parked the item, shortened but structurally identical: a
# single-quoted program containing a for loop, an if, and string concatenation.
PARKED_ITEM_VERIFY = """/home/e/.venv/bin/python -c 'import re,pathlib,sys; root=pathlib.Path("/x"); cites=[]
for p,n in cites:
    f=pathlib.Path(p)
    if not f.is_file(): bad.append(p+":"+n)
print("citations",len(cites)); sys.exit(0)'"""


def test_a_quoted_program_is_not_read_as_shell():
    assert required_binaries(PARKED_ITEM_VERIFY) == ("/home/e/.venv/bin/python",)


def test_the_specific_inventions_are_gone():
    """Named rather than implied. If this regresses, the failure should say
    which fragments came back, not just that a tuple changed shape."""
    heads = required_binaries(PARKED_ITEM_VERIFY)
    for invented in ("p", "n", "not", "p+:+n", "f.is_file", "cites"):
        assert invented not in heads


def test_a_double_quoted_program_too():
    """Single quotes are the common case in a verify; double quotes must not be
    the version that still breaks."""
    command = '/usr/bin/python3 -c "import sys\nprint(1)\nsys.exit(0)"'
    assert required_binaries(command) == ("/usr/bin/python3",)


def test_a_real_newline_still_separates_commands():
    """The control that stops the fix from being "return nothing". A newline
    outside quotes is exactly a `;` and every head after one must still be
    found, or the preflight silently stops probing anything below line one."""
    command = "git status\npytest -q\n/usr/bin/env ruff check ."
    assert required_binaries(command) == ("git", "pytest", "/usr/bin/env")


def test_connectors_and_heads_around_a_quoted_block():
    """Mixed: a multi-line quoted argument with genuine shell on both sides.
    The heads before and after must survive the block between them."""
    command = "mkdir -p out && python -c 'a=1\nb=2\nprint(a+b)' && test -f out"
    # `test` is a shell builtin and is skipped by design; `mkdir` and `python`
    # are the two real binaries, one on each side of the quoted block.
    assert required_binaries(command) == ("mkdir", "python")


def test_an_unterminated_quote_yields_nothing():
    """Negative control on the failure direction. An unbalanced quote is not
    parseable shell, and this function's contract is to yield nothing rather
    than a guess. Inventing a requirement parks a correct item; yielding
    nothing only skips a preflight."""
    assert required_binaries("python -c 'print(1)\necho hi") == ()


def test_the_single_line_case_is_unchanged():
    """Regression floor: the overwhelmingly common shape must be untouched by
    a fix aimed at the rare one."""
    # `cd` is a builtin, so `pytest` is the only requirement here.
    assert required_binaries("cd /tmp && pytest -q -k 'ceiling and alert'") == (
        "pytest",
    )
