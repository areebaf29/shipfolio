"""Turn raw git data into a Facts record.

Every field is measured from the repository. What cannot be measured
stays None and is never reported. Commit-message text (feat:, fix:)
is kept as *topics named in commit messages* - claims by the commit
author, not verified features.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .gitlog import Commit, is_bot, is_revert, list_files, read_file, repo_name

LANG_BY_EXT = {
    ".py": "Python", ".ipynb": "Jupyter", ".js": "JavaScript", ".ts": "TypeScript",
    ".tsx": "TypeScript", ".jsx": "JavaScript", ".java": "Java", ".kt": "Kotlin",
    ".c": "C", ".h": "C", ".cpp": "C++", ".hpp": "C++", ".cs": "C#",
    ".go": "Go", ".rs": "Rust", ".rb": "Ruby", ".php": "PHP", ".swift": "Swift",
    ".sql": "SQL", ".r": "R", ".R": "R", ".scala": "Scala", ".sh": "Shell",
    ".html": "HTML", ".css": "CSS", ".vue": "Vue", ".dart": "Dart",
}

KNOWN_FRAMEWORKS = {
    "fastapi": "FastAPI", "flask": "Flask", "django": "Django", "streamlit": "Streamlit",
    "gradio": "Gradio", "pandas": "pandas", "numpy": "NumPy", "scikit-learn": "scikit-learn",
    "torch": "PyTorch", "tensorflow": "TensorFlow", "transformers": "Transformers",
    "sentence-transformers": "Sentence Transformers", "langchain": "LangChain",
    "pytest": "pytest", "requests": "requests", "sqlalchemy": "SQLAlchemy",
    "plotly": "Plotly", "matplotlib": "Matplotlib", "seaborn": "Seaborn",
    "celery": "Celery", "pydantic": "Pydantic",
}

KNOWN_JS_PACKAGES = {
    "react": "React", "next": "Next.js", "express": "Express", "vue": "Vue",
    "svelte": "Svelte", "axios": "Axios", "jest": "Jest", "tailwindcss": "Tailwind CSS",
}

CONVENTIONAL_RE = re.compile(
    r"^(feat|fix|docs|refactor|perf|test|chore|style|build|ci)(\(.+?\))?!?:\s*(.+)$", re.I
)
TEST_FILE_RE = re.compile(
    r"(^|/)(test_[^/]*\.py|[^/]*_test\.py|[^/]*\.test\.(js|ts|jsx|tsx)|[^/]*\.spec\.(js|ts|jsx|tsx))$"
)
TEST_FUNC_RE = re.compile(r"^\s*def\s+(test_\w+)", re.M)
# Reading every test file in a huge repo is not worth it, so the static count
# stops here and says so when it does.
TEST_FILE_READ_CAP = 200
JS_TEST_RE = re.compile(r"\b(it|test)\(\s*['\"]")


@dataclass
class Facts:
    # repository-level facts (describe the repo, not a person)
    name: str
    commits: int                       # non-merge commits loaded (window)
    human_commits: int                 # non-merge commits excluding bot authors
    reverts: int
    authors: list[str]                 # non-bot author emails
    bot_authors: list[str]
    first_date: str | None
    last_date: str | None
    span_months: float | None
    languages: list[tuple[str, int]]
    frameworks: list[str]
    feature_topics: list[str]          # feat: subjects, author claims, unverified
    fix_count: int
    test_files: int
    test_functions: int
    test_framework: str | None
    has_readme: bool
    has_license: bool
    has_ci: bool
    tracked_files: int
    total_commits: int = 0             # true non-merge total from rev-list
    truncated: bool = False            # True when the window is smaller than total
    # author-level facts (only when --author was given)
    author: str | None = None
    author_commits: int | None = None
    author_share_pct: float | None = None
    author_first_date: str | None = None
    author_last_date: str | None = None
    author_span_months: float | None = None
    author_feature_topics: list[str] = field(default_factory=list)
    author_fix_count: int | None = None
    evidence: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["languages"] = [list(t) for t in self.languages]
        return d


def _months_between(first: str, last: str) -> float:
    try:
        y1, m1, d1 = (int(x) for x in first.split("-"))
        y2, m2, d2 = (int(x) for x in last.split("-"))
    except (ValueError, AttributeError):
        return 0.0
    days = (y2 - y1) * 365.25 + (m2 - m1) * 30.44 + (d2 - d1)
    return round(max(days, 0) / 30.44, 1)


def _topics(commits: list[Commit]) -> tuple[list[str], int, int]:
    """Return (feature topics, fix count, revert count) from commit subjects."""
    topics: list[str] = []
    fixes = 0
    reverts = 0
    seen = set()
    for c in commits:
        if is_revert(c.subject):
            reverts += 1
            continue
        m = CONVENTIONAL_RE.match(c.subject)
        if not m:
            continue
        kind, _, rest = m.groups()
        rest = rest.strip().rstrip(".")
        if kind.lower() == "feat" and rest and rest.lower() not in seen:
            seen.add(rest.lower())
            topics.append(rest)
        elif kind.lower() == "fix":
            fixes += 1
    return topics, fixes, reverts


def build_facts(
    repo: Path,
    commits: list[Commit],
    author_commits: list[Commit] | None = None,
    author: str | None = None,
    total_commits: int | None = None,
) -> Facts:
    files = list_files(repo)
    name = repo_name(repo)

    humans = [c for c in commits if not is_bot(c.author_name, c.author_email)]
    bots = sorted({c.author_email for c in commits if is_bot(c.author_name, c.author_email)})
    authors = sorted({c.author_email for c in humans if c.author_email})
    dates = sorted(c.date for c in commits if c.date)
    first = dates[0] if dates else None
    last = dates[-1] if dates else None

    lang_counts: dict[str, int] = {}
    for f in files:
        lang = LANG_BY_EXT.get(Path(f).suffix)
        if lang:
            lang_counts[lang] = lang_counts.get(lang, 0) + 1
    languages = sorted(lang_counts.items(), key=lambda kv: (-kv[1], kv[0]))

    frameworks: set[str] = set()
    for manifest in ("requirements.txt", "pyproject.toml", "setup.py", "Pipfile"):
        text = read_file(repo, manifest).lower()
        if not text:
            continue
        for pkg, disp in KNOWN_FRAMEWORKS.items():
            if re.search(rf"(^|[^a-z0-9]){re.escape(pkg)}([^a-z0-9]|$)", text):
                frameworks.add(disp)
    pkg_json = read_file(repo, "package.json").lower()
    if pkg_json:
        for pkg, disp in KNOWN_JS_PACKAGES.items():
            if f'"{pkg}"' in pkg_json:
                frameworks.add(disp)

    frameworks.discard(name)  # a project does not "use" itself
    frameworks = {fw for fw in frameworks if fw.lower() != name.lower()}

    topics, fixes, reverts = _topics(commits)

    test_files = [f for f in files if TEST_FILE_RE.search(f)]
    test_functions = 0
    for f in test_files[:TEST_FILE_READ_CAP]:
        text = read_file(repo, f)
        if f.endswith(".py"):
            test_functions += len(TEST_FUNC_RE.findall(text))
        else:
            test_functions += len(JS_TEST_RE.findall(text))

    # Only name a test framework when it is a declared dependency -
    # a test_*.py filename alone does not make it pytest (could be
    # unittest or arbitrary text).
    test_framework = None
    if test_files:
        if any(f.endswith(".py") for f in test_files) and "pytest" in frameworks:
            test_framework = "pytest"
        elif any(not f.endswith(".py") for f in test_files) and "Jest" in frameworks:
            test_framework = "Jest"

    lower_files = {f.lower() for f in files}
    has_readme = any(f.startswith("readme") for f in lower_files)
    has_license = any(f.startswith("license") or f.startswith("copying") for f in lower_files)
    has_ci = any(f.startswith(".github/workflows/") or f.startswith(".gitlab-ci") for f in lower_files)

    facts = Facts(
        name=name,
        commits=len(commits),
        human_commits=len(humans),
        total_commits=total_commits if total_commits is not None else len(commits),
        truncated=(total_commits is not None and total_commits > len(commits)),
        reverts=reverts,
        authors=authors,
        bot_authors=bots,
        first_date=first,
        last_date=last,
        span_months=_months_between(first, last) if first and last else None,
        languages=languages,
        frameworks=sorted(frameworks),
        feature_topics=topics[:12],
        fix_count=fixes,
        test_files=len(test_files),
        test_functions=test_functions,
        test_framework=test_framework,
        has_readme=has_readme,
        has_license=has_license,
        has_ci=has_ci,
        tracked_files=len(files),
        evidence={
            "commit_window": f"{first} to {last}" if first and last else "no commits",
            "commit_count": "non-merge commits from git log; merge commits excluded",
            "language_method": "file-count over git ls-files (not byte size)",
            "feature_topics": "feat: commit subjects - author claims, not verified features",
            "test_count_method": (
                "static count of test functions in test files (no test run)"
                + (f"; only the first {TEST_FILE_READ_CAP} test files were read"
                   if len(test_files) > TEST_FILE_READ_CAP else "")),
        },
    )

    if author and author_commits is not None:
        a_humans = [c for c in author_commits if not is_bot(c.author_name, c.author_email)]
        a_topics, a_fixes, _ = _topics(author_commits)
        a_dates = sorted(c.date for c in author_commits if c.date)
        facts.author = author
        facts.author_commits = len(a_humans)
        if facts.human_commits:
            facts.author_share_pct = round(100.0 * len(a_humans) / facts.human_commits, 1)
        facts.author_first_date = a_dates[0] if a_dates else None
        facts.author_last_date = a_dates[-1] if a_dates else None
        if a_dates:
            facts.author_span_months = _months_between(a_dates[0], a_dates[-1])
        facts.author_feature_topics = a_topics[:12]
        facts.author_fix_count = a_fixes

    return facts
