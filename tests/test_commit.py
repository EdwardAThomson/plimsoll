"""Commit per item (core-plan #13): id in subject, harness identity, unsigned.

The fixture repo is deliberately hostile: the operator's ``user.name`` /
``user.email`` are set, ``commit.gpgsign`` is true, and ``user.signingkey``
points at a key that does not exist — so a commit that forgot ``--no-gpg-sign``
or inherited the operator identity fails these tests loudly rather than
passing by luck of the machine's git config (SPEC.md §9: agent commits are
``build-harness <noreply>``, never signed).
"""

from __future__ import annotations

import subprocess

import pytest

from build_harness.db import open_db
from build_harness.events import append_event, events_path
from build_harness.loop import (
    HARNESS_AUTHOR_EMAIL,
    HARNESS_AUTHOR_NAME,
    commit_item,
    stage_all,
)

OPERATOR_NAME = "Operator Operatorson"
OPERATOR_EMAIL = "operator@example.invalid"
ITEM = "i_aaaaaaaaaaaa"


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", OPERATOR_NAME)
    _git(root, "config", "user.email", OPERATOR_EMAIL)
    (root / "README.md").write_text("hello repo\n", encoding="utf-8")
    _git(root, "add", "-A")
    # Fixture's own setup commit opts out explicitly — the machine's global
    # config may itself demand signing (this box's does).
    _git(root, "commit", "-q", "--no-gpg-sign", "-m", "initial")
    _git(root, "config", "commit.gpgsign", "true")
    _git(root, "config", "user.signingkey", "0000000000000000")
    return root


def test_subject_cites_item_id(repo):
    (repo / "out.txt").write_text("built\n", encoding="utf-8")
    commit_item(repo, ITEM, "do the thing")
    assert _git(repo, "log", "-1", "--format=%s").strip() == f"{ITEM}: do the thing"


def test_body_appended_below_subject(repo):
    commit_item(repo, ITEM, "do the thing", body="summary line")
    subject, _, body = _git(repo, "log", "-1", "--format=%B").strip().partition("\n\n")
    assert subject == f"{ITEM}: do the thing"
    assert body == "summary line"


def test_identity_is_harness_not_operator(repo):
    (repo / "out.txt").write_text("built\n", encoding="utf-8")
    commit_item(repo, ITEM, "do the thing")
    an, ae, cn, ce = _git(repo, "log", "-1", "--format=%an%n%ae%n%cn%n%ce").splitlines()
    assert (an, cn) == (HARNESS_AUTHOR_NAME, HARNESS_AUTHOR_NAME)
    assert (ae, ce) == (HARNESS_AUTHOR_EMAIL, HARNESS_AUTHOR_EMAIL)
    assert OPERATOR_NAME not in (an, cn)
    assert OPERATOR_EMAIL not in (ae, ce)


def test_unsigned_despite_gpgsign_true(repo):
    # commit.gpgsign=true with a nonexistent signingkey: a commit that did not
    # pass --no-gpg-sign would raise CalledProcessError before this assert.
    commit_item(repo, ITEM, "do the thing")
    raw = _git(repo, "cat-file", "commit", "HEAD")
    assert "gpgsig" not in raw


def test_harness_state_never_staged(repo):
    conn = open_db(repo)
    conn.close()
    assert (repo / ".harness" / ".gitignore").read_text(encoding="utf-8") == "*\n"
    (repo / "out.txt").write_text("built\n", encoding="utf-8")
    files, insertions, _ = stage_all(repo)
    assert (files, insertions) == (1, 1)  # out.txt only, nothing under .harness/
    info = commit_item(repo, ITEM, "do the thing")
    committed = _git(
        repo, "diff-tree", "--no-commit-id", "--name-only", "--root", "-r", info.sha
    ).splitlines()
    assert committed == ["out.txt"]
    assert _git(repo, "status", "--porcelain").strip() == ""


def test_gitignore_added_to_preexisting_state_dir(repo):
    # Upgrade path: a state dir created before the self-ignore rule existed
    # gains the .gitignore on the next open_db, so its contents stay unswept.
    state = repo / ".harness"
    state.mkdir()
    (state / "stray.txt").write_text("pre-existing state\n", encoding="utf-8")
    conn = open_db(repo)
    conn.close()
    assert (state / ".gitignore").read_text(encoding="utf-8") == "*\n"
    assert stage_all(repo) == (0, 0, 0)


def test_append_event_restores_self_ignore(repo):
    conn = open_db(repo)
    conn.execute(
        "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
        " started_at) VALUES ('r_000000000001', 'p', 'closed', 'g', 'create',"
        " 'faux', 'faux-1', 0)"
    )
    conn.commit()
    (repo / ".harness" / ".gitignore").unlink()
    append_event(conn, events_path(repo), "r_000000000001", "run.started")
    conn.close()
    assert (repo / ".harness" / ".gitignore").read_text(encoding="utf-8") == "*\n"
    assert stage_all(repo) == (0, 0, 0)


def test_allow_empty_holds(repo):
    before = int(_git(repo, "rev-list", "--count", "HEAD").strip())
    commit_item(repo, ITEM, "no diff, still a commit")
    assert int(_git(repo, "rev-list", "--count", "HEAD").strip()) == before + 1
