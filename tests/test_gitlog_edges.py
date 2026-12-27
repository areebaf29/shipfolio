"""Edge cases in reading git output: hostile bytes, odd subjects, revert names.

Each of these started as a real failure: a repository that made shipfolio
crash, or a commit it silently dropped or mis-counted.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shipfolio.cli import main  # noqa: E402
from shipfolio.facts import build_facts  # noqa: E402
from shipfolio.gitlog import is_revert, read_commits  # noqa: E402
from shipfolio.report import project_summary  # noqa: E402

from test_shipfolio import BOT, ME, commit, git  # noqa: E402


@pytest.fixture
def git_repo(tmp_path):
    """An initialised, empty git repository."""
    r = tmp_path / "demo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    return r


def test_invalid_utf8_author_name_does_not_crash(git_repo):
    """Commit metadata is bytes. A latin-1 name used to kill the whole scan.

    git itself converts a name given through the environment, so this writes a
    commit object the way an import from another tool leaves one: raw bytes.
    """
    (git_repo / "a.txt").write_text("a\n")
    git(git_repo, "add", "a.txt")
    tree = subprocess.run(["git", "-C", str(git_repo), "write-tree"],
                          capture_output=True, text=True, check=True).stdout.strip()
    raw = (b"tree " + tree.encode() + b"\n"
           b"author Jos\xe9 <j@example.com> 1772359200 +0000\n"
           b"committer Jos\xe9 <j@example.com> 1772359200 +0000\n"
           b"\ncaf\xe9 fix\n")
    sha = subprocess.run(["git", "-C", str(git_repo), "hash-object", "-w", "-t", "commit", "--stdin"],
                         input=raw, capture_output=True, check=True).stdout.decode().strip()
    git(git_repo, "update-ref", "refs/heads/main", sha)
    commits = read_commits(git_repo)  # must not raise UnicodeDecodeError
    assert len(commits) == 1
    assert "\ufffd" in commits[0].author_name
    assert commits[0].date == "2026-03-01"


def test_subject_containing_the_field_separator_is_kept(git_repo):
    """git separates log fields with \\x1f; a subject using it must not vanish."""
    commit(git_repo, "a.txt", "a\n", "first", date="2026-03-01T10:00:00")
    commit(git_repo, "b.txt", "b\n", "fix: split on \x1f before parsing",
           date="2026-03-02T10:00:00")
    commits = read_commits(git_repo)
    assert len(commits) == 2
    assert commits[0].subject.startswith("fix: split on")
    f = build_facts(git_repo, commits)
    assert f.commits == 2
    assert f.fix_count == 1


def test_revert_detection_is_not_a_prefix_match():
    assert is_revert('Revert "feat: add helper"')
    assert is_revert("revert: undo the cache change")
    assert is_revert("revert")
    # Not revert commits, though they start with the same letters.
    assert not is_revert("reverted the parser to the old grammar")
    assert not is_revert("revert-config-flag")


def test_past_tense_commit_is_not_counted_as_a_revert(git_repo):
    commit(git_repo, "a.txt", "a\n", "reverted the parser to the old grammar",
           date="2026-03-01T10:00:00")
    commit(git_repo, "b.txt", "b\n", 'Revert "feat: add helper"',
           date="2026-03-02T10:00:00")
    f = build_facts(git_repo, read_commits(git_repo))
    assert f.reverts == 1


def test_a_capped_test_file_read_is_stated_in_the_summary(git_repo, monkeypatch):
    """The static test count reads at most a fixed number of files. When the
    repository has more, the summary has to say the count is partial."""
    import shipfolio.facts as facts_module

    for i in range(3):
        commit(git_repo, f"tests/test_{i}.py", "def test_x():\n    pass\n", f"test: {i}")
    monkeypatch.setattr(facts_module, "TEST_FILE_READ_CAP", 1)
    f = facts_module.build_facts(git_repo, read_commits(git_repo))
    assert f.test_files == 3
    assert f.test_functions == 1
    assert "only the first 1 test files" in f.evidence["test_count_method"]
    summary = " ".join(project_summary(f))
    assert "only the first files were read" in summary


def test_a_repository_under_the_cap_gets_no_caveat(git_repo):
    commit(git_repo, "tests/test_one.py", "def test_x():\n    pass\n", "test: one")
    f = build_facts(git_repo, read_commits(git_repo))
    assert "only the first" not in f.evidence["test_count_method"]
    assert "only the first" not in " ".join(project_summary(f))
