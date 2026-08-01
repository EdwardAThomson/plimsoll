"""The preamble commit lands on a repo the operator already had.

`_ensure_repo` disables commit signing, but only on a repo it *creates*: it
returns early when `.git` already exists, which is every `adopt` run. So a run
against an existing repository inherits whatever the operator's global git
config says, and this box says `commit.gpgsign=true` with `gpg.format=ssh`.

Run r_8c3fa83af970 died on exactly that. SURVEY, INTERPRET and PLAN all
succeeded, eleven items froze, and then the preamble commit asked for an SSH
key passphrase and failed. The run was left with a frozen checklist, no
commit, and no loop — and because the preamble has no checkpoint (LATER.md),
all of that work had to be paid for again.

SPEC.md §9 already says agent commits are unsigned. `loop.commit_item` passes
`--no-gpg-sign` for that reason; the preamble commit did not.

The fix is a per-command flag rather than repo config on purpose: writing
`commit.gpgsign=false` into an adopted repository would be the harness editing
the operator's repo to suit itself, which is the same class of thing as
overwriting a human-authored file.
"""

from __future__ import annotations

import subprocess

import pytest

from plimsoll.cli import _commit_preamble, _ensure_repo

RUN_ID = "r_1234567890ab"


def _git(root, *args, check=True):
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=check,
    )


@pytest.fixture
def signing_repo(tmp_path):
    """An existing repo that would fail to sign, as an adopted repo can.

    `gpg.format=ssh` with a signing key that does not exist makes any signed
    commit fail — the same shape as a real key whose passphrase nobody can
    type, without needing a key or an agent in the test environment.
    """
    root = tmp_path / "adopted"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "operator")
    _git(root, "config", "user.email", "operator@example.invalid")
    _git(root, "config", "commit.gpgsign", "true")
    _git(root, "config", "gpg.format", "ssh")
    _git(root, "config", "user.signingkey", str(tmp_path / "nonexistent_key"))
    (root / "README.md").write_text("pre-existing work\n", encoding="utf-8")
    # The operator's own first commit is theirs, and is signed by their config
    # in real life; here it just has to exist, so it bypasses signing.
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--no-gpg-sign", "-m", "operator's commit")
    return root


def test_the_preamble_commits_on_a_repo_configured_to_sign(signing_repo):
    """The regression. Before the fix this raised CliError from git's
    'failed to write commit object', after PLAN had already frozen."""
    _ensure_repo(signing_repo)  # adopt path: returns early, changes nothing
    (signing_repo / "SPEC.md").write_text("# spec\n", encoding="utf-8")

    _commit_preamble(signing_repo, RUN_ID)

    subject = _git(signing_repo, "log", "-1", "--format=%s").stdout.strip()
    assert subject == f"{RUN_ID}: spec, assumptions and frozen checklist"
    assert "SPEC.md" in _git(
        signing_repo, "show", "--name-only", "--format=", "HEAD"
    ).stdout


def test_the_commit_is_unsigned(signing_repo):
    """SPEC.md §9, and the actual point: not 'signing was skipped this once'
    but 'the harness does not sign with the operator's key'. `%G?` reports
    'N' for an unsigned commit."""
    _ensure_repo(signing_repo)
    (signing_repo / "SPEC.md").write_text("# spec\n", encoding="utf-8")
    _commit_preamble(signing_repo, RUN_ID)
    assert _git(signing_repo, "log", "-1", "--format=%G?").stdout.strip() == "N"


def test_the_operators_repo_config_is_untouched(signing_repo):
    """The reason this is a flag and not a config write. An adopted repo
    belongs to the operator; a harness that edits their signing policy to make
    its own commit work has changed something it was not asked to change."""
    _ensure_repo(signing_repo)
    (signing_repo / "SPEC.md").write_text("# spec\n", encoding="utf-8")
    _commit_preamble(signing_repo, RUN_ID)
    assert (
        _git(signing_repo, "config", "--local", "commit.gpgsign").stdout.strip()
        == "true"
    )


def test_a_created_repo_still_gets_signing_disabled(tmp_path):
    """Negative control on the other half: `_ensure_repo` must keep doing what
    it does for repos it creates. A fix that moved everything to the flag and
    dropped the config would pass every test above and quietly change how a
    fresh run's repo is set up."""
    root = tmp_path / "fresh"
    root.mkdir()
    _ensure_repo(root)
    assert (
        _git(root, "config", "--local", "commit.gpgsign").stdout.strip() == "false"
    )


def test_nothing_to_commit_is_not_an_error(signing_repo):
    """Negative control: the early return still works. A run whose preamble
    wrote no files must not fail, and must not create an empty commit."""
    _ensure_repo(signing_repo)
    before = _git(signing_repo, "rev-parse", "HEAD").stdout.strip()
    _commit_preamble(signing_repo, RUN_ID)
    assert _git(signing_repo, "rev-parse", "HEAD").stdout.strip() == before
