"""Tests for shipfolio, run against throwaway git repositories."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shipfolio.cli import main, md_escape  # noqa: E402
from shipfolio.facts import build_facts  # noqa: E402
from shipfolio.gitlog import (  # noqa: E402
    ShipfolioError,
    ensure_repo,
    match_author,
    read_commits,
    read_file,
)
from shipfolio.report import contribution_facts, project_summary  # noqa: E402

ME = ("A Dev", "adev@example.com")
OTHER = ("Other Dev", "other@example.com")
BOT = ("dependabot[bot]", "dependabot[bot]@users.noreply.github.com")


def git(repo: Path, *args: str, env_extra: dict | None = None) -> None:
    env = dict(os.environ)
    env.setdefault("GIT_AUTHOR_NAME", ME[0])
    env.setdefault("GIT_AUTHOR_EMAIL", ME[1])
    env.setdefault("GIT_COMMITTER_NAME", ME[0])
    env.setdefault("GIT_COMMITTER_EMAIL", ME[1])
    env.setdefault("GIT_AUTHOR_DATE", "2026-03-12T10:00:00")
    env.setdefault("GIT_COMMITTER_DATE", "2026-03-12T10:00:00")
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True, env=env)
    assert proc.returncode == 0, proc.stderr


def commit(repo: Path, filename: str, content, subject: str,
           who: tuple = ME, date: str = "2026-03-12T10:00:00") -> None:
    p = repo / filename
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        p.write_bytes(content)
    else:
        p.write_text(content)
    git(repo, "add", filename)
    git(repo, "commit", "-m", subject, env_extra={
        "GIT_AUTHOR_NAME": who[0], "GIT_AUTHOR_EMAIL": who[1],
        "GIT_COMMITTER_NAME": who[0], "GIT_COMMITTER_EMAIL": who[1],
        "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date,
    })


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "demo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    return r


@pytest.fixture
def full_repo(repo: Path) -> Path:
    """A realistic single-author Python project."""
    commit(repo, "requirements.txt", "fastapi\npytest\npandas>=2\n", "chore: add deps")
    commit(repo, "app/main.py", "from fastapi import FastAPI\napp = FastAPI()\n", "feat: add api entrypoint")
    commit(repo, "app/util.py", "def helper():\n    return 1\n", "feat: add helper")
    commit(repo, "tests/test_main.py", "def test_a():\n    pass\n\ndef test_b():\n    pass\n", "test: add tests")
    commit(repo, "tests/test_util.py", "def test_c():\n    pass\n", "test: more tests")
    commit(repo, "README.md", "# demo\n", "docs: add readme")
    commit(repo, "LICENSE", "MIT\n", "chore: add license")
    commit(repo, ".github/workflows/ci.yml", "name: ci\n", "ci: add workflow")
    commit(repo, "app/bug.py", "x = 1\n", "fix: repair crash")
    return repo


def test_not_a_repo(tmp_path, capsys):
    assert main([str(tmp_path)]) == 2
    assert "not a git repository" in capsys.readouterr().err


def test_missing_path(capsys):
    assert main(["/no/such/path/here"]) == 2
    assert "does not exist" in capsys.readouterr().err


def test_empty_repo(repo, capsys):
    assert main([str(repo)]) == 1
    assert "no commits" in capsys.readouterr().err


def test_full_repo_facts(full_repo):
    commits = read_commits(full_repo)
    f = build_facts(full_repo, commits)
    assert f.commits == 9
    assert f.human_commits == 9
    assert f.authors == [ME[1]]
    assert f.tracked_files == 9
    langs = dict(f.languages)
    assert langs["Python"] == 5
    assert set(f.frameworks) == {"FastAPI", "pytest", "pandas"}
    assert f.test_files == 2
    assert f.test_functions == 3
    assert f.test_framework == "pytest"
    assert f.has_readme and f.has_license and f.has_ci
    assert sorted(f.feature_topics) == ["add api entrypoint", "add helper"]
    assert f.fix_count == 1


def test_merge_commits_excluded(repo):
    commit(repo, "a.txt", "1", "feat: base")
    git(repo, "checkout", "-q", "-b", "side")
    commit(repo, "b.txt", "2", "feat: side work")
    git(repo, "checkout", "-q", "main")
    commit(repo, "c.txt", "3", "feat: main work")
    git(repo, "merge", "--no-ff", "-m", "Merge branch 'side'", "side")
    commits = read_commits(repo)
    assert len(commits) == 3
    assert all(not c.subject.startswith("Merge") for c in commits)


def test_bot_authors_excluded(full_repo):
    commit(full_repo, ".github/dependabot.yml", "v: 2\n", "chore: bump deps",
           who=BOT, date="2026-04-01T10:00:00")
    commits = read_commits(full_repo)
    f = build_facts(full_repo, commits)
    assert f.commits == 10
    assert f.human_commits == 9
    assert f.authors == [ME[1]]
    assert f.bot_authors == [BOT[1]]
    summary = " ".join(project_summary(f))
    assert "Bot accounts" in summary


def test_reverts_excluded_from_topics(full_repo):
    commit(full_repo, "app/rev.py", "x = 0\n", "Revert \"feat: add helper\"",
           date="2026-04-02T10:00:00")
    commits = read_commits(full_repo)
    f = build_facts(full_repo, commits)
    assert f.reverts == 1
    assert "add helper" in f.feature_topics
    assert all("Revert" not in t for t in f.feature_topics)


def test_multi_author_withholds(full_repo, capsys):
    commit(full_repo, "other.py", "y = 2\n", "feat: someone else's work",
           who=OTHER, date="2026-05-01T10:00:00")
    assert main([str(full_repo)]) == 0
    out = capsys.readouterr().out
    assert "withheld" in out
    assert "--author" in out
    assert "Recorded under one identity" not in out


def test_author_attribution(full_repo, capsys):
    for i in range(4):
        commit(full_repo, f"o{i}.py", f"y = {i}\n", f"feat: other feature {i}",
               who=OTHER, date=f"2026-05-0{i+1}T10:00:00")
    assert main([str(full_repo), "--author", "adev@example.com"]) == 0
    out = capsys.readouterr().out
    assert "9 of 13 non-merge commits in demo (69.2%) are recorded under the identity 'adev@example.com'" in out
    assert "not verified identity" in out


def test_all_commits_one_identity(full_repo, capsys):
    assert main([str(full_repo), "--author", "A Dev"]) == 0
    out = capsys.readouterr().out
    assert "All 9 non-merge commits in demo" in out
    assert "recorded under the identity 'adev@example.com'" in out


def test_contribution_lines_have_no_static_counts(full_repo, capsys):
    """Static tree counts (test definitions) stay out of contribution lines."""
    assert main([str(full_repo), "--author", "adev@example.com"]) == 0
    out = capsys.readouterr().out
    section = out.split("Recorded under one identity")[-1]
    assert "test" not in section.lower()
    # the summary still reports them as repository facts
    assert "3 test definitions" in out


def test_no_authored_achievement_verbs(full_repo, capsys):
    assert main([str(full_repo), "--author", "adev@example.com", "--evidence"]) == 0
    out = capsys.readouterr().out
    for verb in ("Built", "Wrote", "Implemented", "Developed", "Achieved", "Created"):
        assert verb not in out


def test_ambiguous_author_match(full_repo, capsys):
    # same full name, different emails: an exact name match still hits two identities
    commit(full_repo, "x.py", "x = 1\n", "feat: x",
           who=("A Dev", "adev2@example.com"), date="2026-05-01T10:00:00")
    assert main([str(full_repo), "--author", "A Dev"]) == 0
    out = capsys.readouterr().out
    assert "distinct identities" in out
    assert "adev@example.com" in out and "adev2@example.com" in out
    assert "Recorded under one identity" not in out


def test_author_match_is_literal_not_regex(full_repo, capsys):
    commit(full_repo, "r.py", "r = 1\n", "feat: r",
           who=("Re Gex", "a.dev+1@example.com"), date="2026-05-01T10:00:00")
    # a regex would match aXdev+1@example.com; a literal match must not
    assert main([str(full_repo), "--author", "aXdev+1@example.com"]) == 0
    assert "No commits matched" in capsys.readouterr().out
    # partial email no longer matches either
    assert main([str(full_repo), "--author", "a.dev+1"]) == 0
    assert "No commits matched" in capsys.readouterr().out
    # exact email matches
    assert main([str(full_repo), "--author", "A.DEV+1@example.com"]) == 0
    assert "a.dev+1@example.com" in capsys.readouterr().out


def test_match_author_helper(full_repo):
    commits = read_commits(full_repo)
    assert len(match_author(commits, "adev@example.com")) == 9
    assert len(match_author(commits, "A DEV")) == 9  # case-insensitive name
    assert match_author(commits, "adev") == []
    assert match_author(commits, "") == []


def test_author_no_match(full_repo, capsys):
    assert main([str(full_repo), "--author", "nobody@example.com"]) == 0
    out = capsys.readouterr().out
    assert "No commits matched" in out


def test_control_characters_sanitized(full_repo, capsys):
    nasty = "feat: ok\x1b[31m RED \x1b[0m\x07 done"
    commit(full_repo, "nasty.py", "z = 1\n", nasty, date="2026-04-01T10:00:00")
    assert main([str(full_repo)]) == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out and "\x07" not in out
    assert "RED" in out  # the printable content survives


def test_binary_and_large_files(repo, capsys):
    commit(repo, "big.bin", b"\x00\x01\xff" * 1_000_000, "chore: add 3MB binary")
    commit(repo, "logo.png", bytes(range(256)) * 100, "chore: add png")
    commit(repo, "main.py", "print('hi')\n", "feat: hello")
    commit(repo, "tests/test_main.py", "def test_hi():\n    pass\n", "test: one")
    assert main([str(repo)]) == 0
    out = capsys.readouterr().out
    assert "4 non-merge commits" in out
    assert "1 test definition" in out


def test_untrusted_hooks_and_config(repo, capsys, tmp_path):
    """Read-only plumbing never runs repo hooks; crafted config is inert."""
    commit(repo, "main.py", "print('hi')\n", "feat: hello")
    hook = repo / ".git" / "hooks" / "post-commit"
    marker = tmp_path / "hook_ran_marker"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
    hook.chmod(0o755)
    with open(repo / ".git" / "config", "a") as fh:
        fh.write("[include]\n\tpath = /nonexistent/evil.cfg\n")
    assert main([str(repo), "--author", "adev@example.com"]) == 0
    assert not marker.exists()
    assert "Recorded under one identity" in capsys.readouterr().out


def test_dotdot_path_guard(repo):
    commit(repo, "main.py", "x = 1\n", "feat: x")
    assert read_file(repo, "../../etc/passwd") == ""
    assert read_file(repo, "a/../../b") == ""


def test_json_output(full_repo, capsys):
    assert main([str(full_repo), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["repository"] == "demo"
    assert isinstance(data["summary"], list) and data["summary"]
    assert data["contribution_facts"] == []
    assert data["withheld"] is False
    assert data["ambiguous_author_match"] == []


def test_json_with_author(full_repo, capsys):
    assert main([str(full_repo), "--author", "adev@example.com", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["contribution_facts"]
    assert all("evidence" in b for b in data["contribution_facts"])


def test_json_ambiguous(full_repo, capsys):
    commit(full_repo, "x.py", "x = 1\n", "feat: x",
           who=("A Dev", "adev2@example.com"), date="2026-05-01T10:00:00")
    assert main([str(full_repo), "--author", "A Dev", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["contribution_facts"] == []
    assert sorted(data["ambiguous_author_match"]) == ["adev2@example.com", "adev@example.com"]


def test_facts_flag(full_repo, capsys):
    assert main([str(full_repo), "--facts"]) == 0
    out = capsys.readouterr().out
    assert "Commits:" in out and "Languages:" in out


def test_markdown_output(full_repo, capsys):
    assert main([str(full_repo), "--author", "adev@example.com", "--md", "--evidence"]) == 0
    out = capsys.readouterr().out
    assert "### Recorded under one identity" in out
    assert "*evidence:" in out


def test_markdown_escapes_untrusted_text(repo, capsys):
    commit(repo, "m.py", "x = 1\n", "feat: add *em* and <b>html</b> [link]")
    assert main([str(repo), "--md"]) == 0
    out = capsys.readouterr().out
    assert "*em*" not in out  # asterisks escaped
    assert "<b>" not in out    # raw HTML escaped
    assert "\\*em\\*" in out and "&lt;b&gt;" in out


def test_md_escape():
    assert md_escape("a<b>&*c*") == "a&lt;b&gt;&amp;\\*c\\*"


def test_feature_topics_labeled_unverified(full_repo, capsys):
    assert main([str(full_repo)]) == 0
    out = capsys.readouterr().out
    assert "author claims, unverified" in out


def test_identity_labeled_as_metadata(full_repo, capsys):
    assert main([str(full_repo), "--author", "adev@example.com"]) == 0
    out = capsys.readouterr().out
    assert "commit metadata" in out
    assert "not verified identity" in out


def test_js_repo_frameworks(repo):
    commit(repo, "package.json", '{"dependencies": {"react": "^19", "express": "^4"}}', "chore: init")
    commit(repo, "src/app.jsx", "export const a = 1\n", "feat: app")
    commit(repo, "src/app.test.jsx", "it('works', () => {})\ntest('more', () => {})\n", "test: tests")
    commits = read_commits(repo)
    f = build_facts(repo, commits)
    assert "React" in f.frameworks and "Express" in f.frameworks
    assert f.test_functions == 2
    langs = dict(f.languages)
    assert langs["JavaScript"] == 2


def test_ensure_repo_accepts_git_dir(repo):
    assert ensure_repo(repo) == repo.resolve()
    with pytest.raises(ShipfolioError):
        ensure_repo(repo / "nope")


def test_symlink_not_followed(repo):
    commit(repo, "main.py", "x = 1\n", "feat: x")
    (repo / "link.py").symlink_to("/etc/passwd")
    git(repo, "add", "link.py")
    git(repo, "commit", "-m", "chore: add symlink")
    assert read_file(repo, "link.py") == ""
    commits = read_commits(repo)
    f = build_facts(repo, commits)  # must not crash or leak /etc/passwd
    assert f.tracked_files == 2


def test_read_file_memory_cap(repo):
    commit(repo, "big_test_data.txt", "A" * 5_000_000, "chore: big file")
    out = read_file(repo, "big_test_data.txt", max_bytes=1000)
    assert len(out) == 1000


def test_filename_with_newline(repo, capsys):
    commit(repo, "we\nird.py", "x = 1\n", "feat: newline name")
    assert main([str(repo)]) == 0
    out = capsys.readouterr().out
    assert "1 non-merge commit" in out
    f = build_facts(repo, read_commits(repo))
    assert f.tracked_files == 1  # not split into two bogus names


def test_newline_name_and_sanitized_lookalike_coexist(repo):
    """A control-char name and its sanitized twin are different files.

    If paths were sanitized before use, 'we\\nird.py' would silently become
    'weird.py' and one file's contents would be read for the other.
    """
    commit(repo, "we\nird.py", "def marker_newline():\n    return 'nl'\n", "feat: nl")
    commit(repo, "weird.py", "def marker_plain():\n    return 'plain'\n", "feat: plain")
    commit(repo, "tests/test_a.py", "def test_a():\n    pass\n", "test: a")
    f = build_facts(repo, read_commits(repo))
    assert f.tracked_files == 3
    assert "marker_newline" in read_file(repo, "we\nird.py")
    assert "marker_plain" in read_file(repo, "weird.py")
    assert "marker_plain" not in read_file(repo, "we\nird.py")


def test_facts_json_stays_parseable_when_ambiguous(full_repo, capsys):
    commit(full_repo, "x.py", "x = 1\n", "feat: x",
           who=("A Dev", "adev2@example.com"), date="2026-05-01T10:00:00")
    assert main([str(full_repo), "--facts", "--json", "--author", "A Dev"]) == 0
    data = json.loads(capsys.readouterr().out)  # must not raise
    assert sorted(data["ambiguous_author_match"]) == ["adev2@example.com", "adev@example.com"]
    assert data["author"] is None


def test_max_commits_must_be_positive(full_repo, capsys):
    assert main([str(full_repo), "--max-commits", "0"]) == 2
    assert "positive" in capsys.readouterr().err
    assert main([str(full_repo), "--max-commits", "-5"]) == 2


def test_truncation_reported(full_repo, capsys):
    assert main([str(full_repo), "--max-commits", "2"]) == 0
    out = capsys.readouterr().out
    assert "most recent 2 commits of 9 non-merge commits total" in out


def test_facts_flag_reports_ambiguity(full_repo, capsys):
    commit(full_repo, "x.py", "x = 1\n", "feat: x",
           who=("A Dev", "adev2@example.com"), date="2026-05-01T10:00:00")
    assert main([str(full_repo), "--facts", "--author", "A Dev"]) == 0
    out = capsys.readouterr().out
    assert "distinct" in out and "identities" in out
    assert "Identity A Dev" not in out


def test_no_pytest_claim_without_declared_dep(repo, capsys):
    commit(repo, "main.py", "import unittest\n", "feat: app")
    commit(repo, "tests/test_main.py",
           "import unittest\n\ndef test_a():\n    pass\n", "test: unittest style")
    f = build_facts(repo, read_commits(repo))
    assert f.test_functions == 1
    assert f.test_framework is None
    assert main([str(repo)]) == 0
    out = capsys.readouterr().out
    assert "1 test definition" in out and "pytest" not in out.lower().replace("py.test", "")
