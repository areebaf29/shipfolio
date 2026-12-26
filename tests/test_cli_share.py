"""The contribution line must not print a share it cannot compute."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shipfolio.cli import main  # noqa: E402

from test_shipfolio import BOT, ME, commit, git  # noqa: E402


@pytest.fixture
def git_repo(tmp_path):
    r = tmp_path / "demo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    return r


def test_no_human_commits_reports_no_share_not_none(git_repo, capsys):
    """A repo whose only commit is a bot's has no human share to print."""
    commit(git_repo, "a.txt", "a\n", "chore: bump", who=BOT,
           date="2026-03-01T10:00:00")
    assert main([str(git_repo), "--facts", "--author", BOT[1]]) == 0
    out = capsys.readouterr().out
    assert "None%" not in out
    assert "no human commits in window" in out


def test_unknown_author_reports_zero_commits(git_repo, capsys):
    commit(git_repo, "a.txt", "a\n", "first", who=ME, date="2026-03-01T10:00:00")
    assert main([str(git_repo), "--facts", "--author", "nobody@example.com"]) == 0
    out = capsys.readouterr().out
    assert "0 commits" in out
    assert "0.0% of human commits" in out
