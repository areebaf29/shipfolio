"""What shipfolio does when git itself is missing, unhelpful, or unparsable.

Each case here is a branch that a normal repository never reaches, so nothing
else in the suite covers it: no git binary on PATH, no origin remote, a remote
URL without a usable name, and a file that points outside the repository.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shipfolio.gitlog import (  # noqa: E402
    ShipfolioError,
    _run_git,
    _run_git_bytes,
    read_file,
    repo_name,
    total_non_merge_commits,
)


def test_a_missing_git_binary_says_so_for_text_output(tmp_path, monkeypatch):
    def explode(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(subprocess, "run", explode)
    with pytest.raises(ShipfolioError, match="git is not installed"):
        _run_git(tmp_path, ["log"])


def test_a_missing_git_binary_says_so_for_byte_output(tmp_path, monkeypatch):
    def explode(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(subprocess, "run", explode)
    with pytest.raises(ShipfolioError, match="git is not installed"):
        _run_git_bytes(tmp_path, ["cat-file", "-p", "HEAD"])


def test_a_failing_byte_command_reports_git_stderr(tmp_path, monkeypatch):
    class Proc:
        returncode = 128
        stdout = b""
        stderr = b"fatal: not a git repository"

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: Proc())
    with pytest.raises(ShipfolioError, match="not a git repository"):
        _run_git_bytes(tmp_path, ["cat-file", "-p", "HEAD"])


def test_the_folder_name_is_used_when_there_is_no_origin(tmp_path):
    repo = tmp_path / "local-only"
    repo.mkdir()
    assert repo_name(repo) == "local-only"


def test_the_origin_url_is_reduced_to_the_repository_name(tmp_path, monkeypatch):
    repo = tmp_path / "checkout"
    repo.mkdir()
    monkeypatch.setattr(
        "shipfolio.gitlog._run_git",
        lambda path, args: "git@github.com:someone/shipfolio.git\n",
    )
    assert repo_name(repo) == "shipfolio"


def test_an_unparsable_commit_count_is_reported_as_zero(tmp_path, monkeypatch):
    monkeypatch.setattr("shipfolio.gitlog._run_git", lambda path, args: "not a number\n")
    assert total_non_merge_commits(tmp_path) == 0


def test_a_symlink_out_of_the_repository_is_not_followed(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("not part of the project", encoding="utf-8")
    (repo / "link.txt").symlink_to(outside)
    assert read_file(repo, "link.txt") == ""


def test_a_relative_path_escaping_the_repository_is_not_read(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (tmp_path / "outside.txt").write_text("nope", encoding="utf-8")
    assert read_file(repo, "../outside.txt") == ""


def test_a_missing_file_is_an_empty_string_not_an_error(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    assert read_file(repo, "absent.py") == ""
