"""The environment probe (SPEC.md §6): every fact re-derivable, none perishable.

This module had no tests, and both of its stated guarantees were false.

The docstring promised "every fact carries the command that re-derives it".
The interpreter fact recorded `.venv/bin/python` under the probe
`command -v python3`, which answers `/usr/bin/python3` — a different
interpreter, without this project's site-packages. Re-deriving that fact from
its own probe silently substituted the wrong binary.

And `node`/`npm` resolved to `/run/user/<uid>/fnm_multishells/<pid>_<ts>/bin/`
— a per-shell symlink farm on tmpfs. PLAN freezes verify commands, so a frozen
command naming that path stops working when the operator's terminal closes,
and the item is unverifiable forever with no way to correct it.

The first test here is the one that matters: it runs every probe and holds it
to the value it is attached to. An assertion about probes that never executes
a probe is exactly the vacuous verification SPEC.md §3 is about.
"""

from __future__ import annotations

import subprocess

import pytest

from build_harness import environment as env
from build_harness.environment import Fact, _is_volatile, _tool_fact, render


def _run(command: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["sh", "-c", command], capture_output=True, text=True, timeout=30
    )


# --- the probe contract, executed --------------------------------------------


@pytest.mark.parametrize("fact", env.probe(), ids=lambda f: f.name)
def test_every_probe_re_derives_its_own_fact(fact: Fact):
    """Run the probe. It must answer the value it was recorded beside.

    Three tiers, because the honest contract differs by what was recorded:
    absence must fail, an absolute path must come back exactly, and a bare
    name must merely resolve — where the only path on offer is perishable,
    the name is the durable fact and today's path is not.
    """
    proc = _run(fact.probe)
    if fact.value is None:
        assert proc.returncode != 0, (
            f"{fact.name} recorded ABSENT but its probe succeeded:"
            f" {proc.stdout.strip()!r}"
        )
        return
    assert proc.returncode == 0, f"{fact.name}: probe failed — {proc.stderr.strip()!r}"
    if fact.value.startswith("/"):
        assert proc.stdout.strip() == fact.value, (
            f"{fact.name}: probe `{fact.probe}` re-derives"
            f" {proc.stdout.strip()!r}, not the recorded {fact.value!r}"
        )


def test_the_interpreter_probe_names_the_interpreter():
    """The specific regression, asserted by name rather than by parametrize.

    `command -v python3` is the probe that used to be attached to the venv
    interpreter. On a box where they differ, re-deriving swapped in a Python
    with no pytest — which is precisely the tool the verify commands need.
    """
    fact = next(f for f in env.probe() if f.name.startswith("python (use this"))
    assert fact.value is not None
    assert fact.probe == f"command -v {fact.value}"
    assert _run(fact.probe).stdout.strip() == fact.value


def test_absent_tool_probe_actually_fails():
    """The negative control: the ABSENT tier is not vacuously satisfied."""
    fact = _tool_fact("no-such-binary-9f3c1d", None)
    assert fact.value is None
    assert _run(fact.probe).returncode != 0


# --- volatile paths -----------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "/run/user/1000/fnm_multishells/1019_1785413291451/bin/node",
        "/tmp/x/bin/tool",
        "/dev/shm/tool",
        "/run",
    ],
)
def test_volatile_roots_recognised(path):
    assert _is_volatile(path)


@pytest.mark.parametrize(
    "path", ["/usr/bin/git", "/home/e/.local/share/fnm/v1/bin/node", "/opt/tool"]
)
def test_durable_paths_not_flagged(path):
    """The negative control on the flag: it must not condemn ordinary paths.

    A checker that called everything volatile would also 'fix' the bug — by
    reporting every tool by bare name and losing the absolute path that made
    the interpreter usable in the first place.
    """
    assert not _is_volatile(path)
    # `/run-parts` and `/tmpfoo` are not under `/run` and `/tmp`: prefix
    # matching on strings would say otherwise.
    assert not _is_volatile("/run-parts/tool")
    assert not _is_volatile("/tmpfoo/tool")


def test_session_scoped_tool_is_offered_by_name_not_by_path(tmp_path):
    session = "/run/user/1000/fnm_multishells/1019_1785413291451/bin/node"
    fact = _tool_fact("node", session)
    assert fact.value == "node", "a path that dies with the shell must not be the value"
    assert fact.probe == "command -v node"
    assert fact.stable is False
    # The session path is still shown — the operator needs to know which node
    # answered — but as context, not as the thing to write down.
    assert session in fact.note
    assert session not in fact.value


def test_durable_tool_is_offered_by_absolute_path():
    fact = _tool_fact("git", "/usr/bin/git")
    assert fact.value == "/usr/bin/git"
    assert fact.probe == "command -v /usr/bin/git"
    assert fact.stable is True
    assert fact.note == ""


# --- rendering ----------------------------------------------------------------


def test_unstable_fact_renders_a_warning_plan_can_act_on():
    fact = _tool_fact("node", "/run/user/1000/fnm_multishells/9_9/bin/node")
    line = fact.render()
    assert "UNSTABLE" in line
    assert "use the bare name, never the path" in line


def test_absent_fact_renders_absent_not_none():
    assert "ABSENT" in _tool_fact("cargo", None).render()
    assert "None" not in _tool_fact("cargo", None).render()


def test_render_tells_plan_what_to_do_with_an_unstable_path():
    """The prompt block has to carry the rule, not just the flag.

    PLAN never sees the `stable` field — it sees this text. A marker no
    instruction acts on is decoration.
    """
    block = render(
        [_tool_fact("node", "/run/user/1000/fnm_multishells/9_9/bin/node")]
    )
    assert "UNSTABLE" in block
    assert "frozen" in block
    assert "bare name" in block


def test_render_probes_when_given_nothing():
    """The default path is the one the entry point uses (§6: never cached)."""
    block = render()
    assert "re-probed every run, never cached" in block
    assert "python (use this in verify commands)" in block
