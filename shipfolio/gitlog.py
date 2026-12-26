"""Read facts out of a local git repository.

Only the git binary and the Python standard library are used.
Merge commits are excluded from every count. Nothing here estimates
impact, performance or business value - only what the history records.
Only read-only plumbing is used (rev-parse, rev-list, log, ls-files,
config --get); repository hooks never run.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


class ShipfolioError(Exception):
    """Raised for any user-facing failure (not a repo, git missing, ...)."""


BOT_RE = re.compile(
    r"(dependabot|renovate|github-actions|\[bot\]|^bot@|-bot@|codecov|greenkeeper)",
    re.I,
)


def clean(text: str) -> str:
    """Strip control/format characters from untrusted git output.

    Commit subjects, author names and remote URLs are attacker-controlled
    when the repository is not your own; ANSI escapes and control chars
    must never reach the terminal or a Markdown document.
    """
    return "".join(ch for ch in text if ch.isprintable()).strip()


def is_bot(name: str, email: str) -> bool:
    return bool(BOT_RE.search(name) or BOT_RE.search(email))


# git writes 'Revert "<subject>"'. A commit that merely starts with the letters
# (past tense "reverted the parser", or a name like "revert-config") is not one.
REVERT_RE = re.compile(r"^revert\b\s*[\"'=:]|^revert$", re.I)


def is_revert(subject: str) -> bool:
    return bool(REVERT_RE.match(subject.strip()))


@dataclass
class Commit:
    sha: str
    author_name: str
    author_email: str
    date: str  # YYYY-MM-DD
    subject: str


def match_author(commits: list[Commit], query: str) -> list[Commit]:
    """Exact, case-insensitive match on author email or full author name.

    git's own --author matching is a regex, where an 'exact' email can
    match a different identity (. matches any character). Matching here
    is literal: no regex, no partial matches, no surprises.
    """
    q = query.strip().lower()
    if not q:
        return []
    return [
        c for c in commits
        if c.author_email.lower() == q or c.author_name.lower() == q
    ]


def _run_git(repo: Path, args: list[str]) -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            errors="replace",  # commit metadata is bytes; invalid UTF-8 must not crash a scan
            check=False,
        )
    except FileNotFoundError as exc:
        raise ShipfolioError(
            "git is not installed or not on PATH. shipfolio needs the git binary."
        ) from exc
    if proc.returncode != 0:
        raise ShipfolioError(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc.stdout


def _run_git_bytes(repo: Path, args: list[str]) -> bytes:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ShipfolioError(
            "git is not installed or not on PATH. shipfolio needs the git binary."
        ) from exc
    if proc.returncode != 0:
        raise ShipfolioError(
            proc.stderr.decode("utf-8", errors="replace").strip()
            or f"git {' '.join(args)} failed"
        )
    return proc.stdout


def ensure_repo(path: Path) -> Path:
    repo = path.expanduser().resolve()
    if not repo.exists():
        raise ShipfolioError(f"path does not exist: {repo}")
    try:
        _run_git(repo, ["rev-parse", "--git-dir"])
    except ShipfolioError:
        raise ShipfolioError(
            f"{repo} is not a git repository. Point shipfolio at a cloned repo."
        ) from None
    return repo


def repo_name(repo: Path) -> str:
    try:
        url = clean(_run_git(repo, ["config", "--get", "remote.origin.url"]))
        if url:
            base = url.rstrip("/").rsplit("/", 1)[-1]
            if base.endswith(".git"):
                base = base[:-4]
            if base:
                return base
    except ShipfolioError:
        pass
    return repo.name


def total_non_merge_commits(repo: Path) -> int:
    out = _run_git(repo, ["rev-list", "--count", "--no-merges", "HEAD"]).strip()
    try:
        return int(out)
    except ValueError:
        return 0


def read_commits(repo: Path, max_count: int = 20000) -> list[Commit]:
    """Non-merge commits, newest first, at most max_count. Merges never counted."""
    try:
        _run_git(repo, ["rev-parse", "--verify", "HEAD"])
    except ShipfolioError:
        return []  # repository with no commits yet
    fmt = "%H%x1f%an%x1f%ae%x1f%ad%x1f%s"
    args = [
        "log", f"--format={fmt}", "--date=short",
        f"--max-count={max_count}", "--no-merges",
    ]
    out = _run_git(repo, args)
    commits: list[Commit] = []
    for line in out.splitlines():
        # maxsplit: a subject that itself contains the unit separator keeps its text
        parts = line.split("\x1f", 4)
        if len(parts) != 5:
            continue
        sha, name, email, date, subject = parts
        commits.append(Commit(sha.strip(), clean(name), clean(email),
                              date.strip(), clean(subject)))
    return commits


def list_files(repo: Path) -> list[str]:
    """Tracked paths, NUL-delimited so filenames with newlines stay intact.

    Paths are kept RAW (no display sanitization): they address real files
    on disk, and stripping control characters could silently turn one name
    into a different existing file. Sanitize only when displaying, never
    before use.
    """
    out = _run_git_bytes(repo, ["ls-files", "-z"])
    return [
        raw.decode("utf-8", errors="replace")
        for raw in out.split(b"\x00")
        if raw
    ]


def read_file(repo: Path, relpath: str, max_bytes: int = 200_000) -> str:
    """Read a tracked file from the working tree. Returns '' if unreadable.

    Defences, because the repository may be untrusted:
    - '..' path components are refused;
    - symlinks are not followed (a tracked link can point anywhere);
    - the resolved path must stay inside the repository;
    - at most max_bytes are read from disk, so the cap actually bounds
    memory instead of slicing after a full read.
    """
    if ".." in Path(relpath).parts or not relpath:
        return ""
    p = repo / relpath
    try:
        if p.is_symlink():
            return ""
        resolved = p.resolve()
        if not resolved.is_relative_to(repo):
            return ""
        with open(resolved, "rb") as fh:
            data = fh.read(max_bytes)
    except OSError:
        return ""
    return data.decode("utf-8", errors="replace")
