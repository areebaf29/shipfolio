"""The two numeric caps, and what happens when they are given nonsense."""
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shipfolio.cli import main


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True,
                   capture_output=True, text=True)


@pytest.fixture()
def repo(tmp_path):
    r = tmp_path / "proj"
    r.mkdir()
    git(r, "init", "-q")
    git(r, "config", "user.email", "adev@example.com")
    git(r, "config", "user.name", "A Dev")
    (r / "README.md").write_text("# proj\n", encoding="utf-8")
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "first")
    (r / "app.py").write_text("print('hi')\n", encoding="utf-8")
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "second")
    return r


def test_zero_max_bullets_is_rejected(repo, capsys):
    # A cap of 0 used to print a summary with no contribution lines and exit 0.
    assert main([str(repo), "--author", "adev@example.com", "--max-bullets", "0"]) == 2
    assert "--max-bullets must be a positive integer" in capsys.readouterr().err


def test_negative_max_bullets_is_rejected(repo, capsys):
    assert main([str(repo), "--max-bullets", "-3"]) == 2
    assert "--max-bullets must be a positive integer" in capsys.readouterr().err


def test_zero_max_commits_is_rejected(repo, capsys):
    assert main([str(repo), "--max-commits", "0"]) == 2
    assert "--max-commits must be a positive integer" in capsys.readouterr().err


def test_negative_max_commits_is_rejected(repo, capsys):
    assert main([str(repo), "--max-commits", "-1"]) == 2
    assert "--max-commits must be a positive integer" in capsys.readouterr().err


def test_a_valid_max_bullets_still_runs(repo):
    assert main([str(repo), "--author", "adev@example.com", "--max-bullets", "2"]) == 0
