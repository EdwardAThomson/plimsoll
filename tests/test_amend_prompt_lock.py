"""The amend-verify instruction must name every flag the CLI requires.

`fix/amend-door` made `--negative-control` required on `plimsoll amend-verify`,
and both places the step prompt describes that command were still rendering the
old three-flag form. An agent following the instruction verbatim would have had
its amendment refused on the first try, every time, on the one path this
project built for correcting a frozen verify that is wrong.

That is the same failure this repository keeps recording under a different
name: `fb2c9f7` asked the agent for a verify id the prompt had never shown it,
and LATER.md's "unreachable machinery" section is a list of mechanisms reached
by nothing. An instruction that cannot succeed as written is the same bug with
the door built and the key described wrongly.

So this locks the two together. The parser is the authority on what is
required; the prompt is checked against it, not against a copy of it, so a flag
added to the CLI later fails here rather than in a run six hours in.
"""

from __future__ import annotations

import argparse

import pytest

from plimsoll import cli
from plimsoll.loop import PinnedContext, PriorAttempt, assemble_payload

ROOT = "/tmp/some-run-root"
VERIFY_ID = "v_0123456789ab"


def _required_flags(command: str) -> set[str]:
    """Every required optional-argument flag of one subcommand, from argparse."""
    parser = cli.build_parser()
    subparsers = [
        action
        for action in parser._actions
        if isinstance(action, argparse._SubParsersAction)
    ]
    assert len(subparsers) == 1, "cli grew a second subparser group"
    sub = subparsers[0].choices[command]
    return {
        action.option_strings[0]
        for action in sub._actions
        if action.required and action.option_strings
    }


def _pinned(mode: str, *, prior: PriorAttempt | None) -> PinnedContext:
    return PinnedContext(
        goal="a goal",
        item_id="i_0123456789ab",
        statement="a statement",
        state="running",
        verify_commands=("true",),
        blocked=(),
        verify_ids=(VERIFY_ID,),
        mode=mode,
        run_root=ROOT,
        prior_attempt=prior,
    )


def _failed_prior() -> PriorAttempt:
    return PriorAttempt(
        kind="failed",
        attempt_no=1,
        limit=2,
        error="verify failed (1): true",
        verify_id=VERIFY_ID,
        command="true",
        exit_code=1,
        output="nope",
        output_chars=4,
    )


def test_the_retry_correction_block_names_every_required_amend_flag() -> None:
    """The short form, rendered on any retry that followed a verify failure."""
    rendered = assemble_payload(
        "EXECUTE", _pinned("closed", prior=_failed_prior())
    ).render()
    assert "amend-verify" in rendered, "the correction path is not described at all"
    for flag in _required_flags("amend-verify"):
        assert flag in rendered, f"the retry prompt omits the required {flag}"


def test_the_open_run_amend_block_names_every_required_amend_flag() -> None:
    """The long form, rendered on an open run whether or not this is a retry."""
    rendered = assemble_payload("EXECUTE", _pinned("open", prior=None)).render()
    assert "amend-verify" in rendered, "the correction path is not described at all"
    for flag in _required_flags("amend-verify"):
        assert flag in rendered, f"the amend block omits the required {flag}"


def test_the_finding_flags_the_amend_gate_needs_are_described_too() -> None:
    """`amend-verify` is paid for with a finding, so both halves must be usable."""
    rendered = assemble_payload("EXECUTE", _pinned("open", prior=None)).render()
    for flag in _required_flags("finding"):
        assert flag in rendered, f"the amend block omits the required {flag}"


def test_a_flag_the_cli_does_not_require_is_not_demanded_control() -> None:
    """The control: this lock must be capable of failing.

    `--assertion-regex` is a real `verify_cmd` column that `amend-verify`
    deliberately does not expose (LATER.md says so), so it appears in neither
    the parser's required set nor the prompt. Asserting the prompt contains it
    is the same assertion the tests above make, against a flag that is not
    there, and it must fail. Without this, a `_required_flags` that silently
    returned the empty set would make every test above vacuous.
    """
    rendered = assemble_payload(
        "EXECUTE", _pinned("closed", prior=_failed_prior())
    ).render()
    assert _required_flags("amend-verify"), "required-flag discovery returned nothing"
    with pytest.raises(AssertionError):
        assert "--assertion-regex" in rendered
