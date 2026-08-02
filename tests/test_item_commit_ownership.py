"""One item, one commit, and the harness makes it (SPEC.md §9, core-plan #13).

`loop.py`'s docstring has always said it: "The COMMIT session summarizes for
the commit body; the git commit itself is made mechanically by the harness,
citing the item id, as ``plimsoll <noreply>`` and never signed". Nothing ever
said it to the agent. On the delegate path the agent owns its own tool loop
and runs under ``--permission-mode bypassPermissions``
(`executor.DelegateExecutor.run_step`), so there is no gate between it and
git, and a step named COMMIT is an invitation.

Run r_bf597934b31e committed twice for all six of its items. Every pair is the
same shape: the delegate's commit, carrying the item's whole diff under a
model-chosen subject and the ambient git identity, and then the harness's
commit carrying DEVLOG.md and whatever the verify had dropped. So the
mechanical subject and the distinct unsigned identity — the property
DESIGN-DEBT.md files as an axis where this project is ahead of the reviewed
agents — ended up on the commit that contains none of the work.

The instruction is asserted on the rendered payload, which is what the
delegate is actually handed: `StepPayload.render()` is the entire input to
``claude -p``.

What this is not is enforcement. `isolation.COMMIT_LOCK` is a
``threading.RLock`` and the delegate is a separate process, so nothing in the
harness can currently exclude it from git.
"""

from __future__ import annotations

import pytest

from plimsoll.payload import STEPS, PinnedContext, assemble_payload


def _payload(step: str):
    return assemble_payload(
        step,
        PinnedContext(
            goal="build the thing",
            item_id="i_aaaaaaaaaaaa",
            statement="write the storage module",
            state="running",
            verify_commands=("test -f todo/storage.py",),
            verify_ids=("v_0",),
            blocked=(),
        ),
        carry="context",
    )


@pytest.mark.parametrize("step", STEPS)
def test_every_step_is_told_the_commit_is_not_its_own(step):
    """All three, not only the one named after the mistake.

    PREPARE and EXECUTE hold the same tools and the same worktree. An
    instruction that arrives only at COMMIT arrives after two chances to
    commit have already gone by.
    """
    rendered = _payload(step).render()
    assert "The commit is the harness's, not yours" in rendered
    assert "One item, one commit, and the harness makes it" in rendered


@pytest.mark.parametrize("step", STEPS)
def test_the_forbidden_git_commands_are_named(step):
    """Named, not gestured at. "Do not touch git" would also forbid reading
    it, and an agent that cannot run `git status` cannot orient itself."""
    rendered = _payload(step).render()
    for command in ("git commit", "git add", "git reset", "git stash"):
        assert f"`{command}`" in rendered


def test_it_says_what_a_second_commit_actually_costs():
    """A rule with no reason attached is one an agent will reason around.

    What the delegate's commit does is take the diff out of the harness's,
    and that is the sentence that has to be in the prompt.
    """
    rendered = _payload("COMMIT").render()
    assert "takes the diff out of the harness's commit" in rendered
    assert "whatever git identity is ambient" in rendered


def test_reading_git_is_explicitly_still_allowed_control():
    """The control on the prohibition: it must not overreach.

    PREPARE's whole job is orientation and the payload already hands it a
    tracked-file listing; an instruction broad enough to ban `git log` and
    `git diff` would cost the run more than the duplicate commit did.
    """
    rendered = _payload("PREPARE").render()
    assert "Reading git" in rendered
    for allowed in ("git status", "git log", "git diff"):
        assert f"`{allowed}`" in rendered
    assert "Leave your work in the worktree" in rendered
