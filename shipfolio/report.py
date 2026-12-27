"""Render an evidence-backed project summary and contribution facts.

The project summary is the primary output: measured repository facts.
Contribution lines are strictly facts established by history and tree:
which identity the recorded commits carry, and what the tree contains.
They never assert that someone built, wrote or achieved anything -
git metadata records authorship claims, not verified identity, and
imported or squashed code can predate the recorded history.
"""

from __future__ import annotations

from .facts import Facts


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _join(items: list[str]) -> str:
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def project_summary(f: Facts) -> list[str]:
    """Measured facts about the repository, as plain sentences."""
    if f.commits == 0:
        return []
    langs = [lang for lang, _ in f.languages[:3]]
    parts = []
    head = f"{f.name} is a {_join(langs) if langs else 'software'} project"
    if f.frameworks:
        head += f" using {_join(f.frameworks[:4])}"
    head += (
        f", with {_plural(f.human_commits, 'non-merge commit')}"
        f" from {_plural(len(f.authors), 'author')}"
        f" ({f.evidence.get('commit_window', '')})."
    )
    parts.append(head)
    if f.truncated:
        parts.append(
            f"History window: showing the most recent {_plural(f.commits, 'commit')} "
            f"of {_plural(f.total_commits, 'non-merge commit')} total; counts and "
            f"identity matching cover only that window."
        )
    if f.bot_authors:
        parts.append(f"Bot accounts (excluded from author counts): {', '.join(f.bot_authors)}.")
    if f.test_functions:
        fw = f" ({f.test_framework})" if f.test_framework else ""
        counted = f.evidence.get("test_count_method", "")
        scope = " (only the first files were read)" if "only the first" in counted else ""
        parts.append(
            f"The repository contains {_plural(f.test_functions, 'test definition')}{fw} "
            f"in {_plural(f.test_files, 'file')} (static count, not a test run{scope})."
        )
    quality = []
    if f.has_readme:
        quality.append("README")
    if f.has_ci:
        quality.append("CI configuration")
    if f.has_license:
        quality.append("license")
    if quality:
        parts.append(f"Includes {_join(quality)}.")
    if f.reverts:
        parts.append(f"{_plural(f.reverts, 'revert commit')} present; excluded from topic counts.")
    if f.feature_topics:
        parts.append(
            "Feature areas named in commit messages (author claims, unverified): "
            + "; ".join(f.feature_topics[:6]) + "."
        )
    return parts


def contribution_facts(f: Facts, max_bullets: int = 6) -> list[tuple[str, str]]:
    """Facts about one author identity, strictly from commit metadata.

    Empty unless author facts are present and unambiguous. Authorship is
    git metadata (a name/email string on each commit), not verified
    identity - and never evidence of impact, skill or performance.
    """
    if f.author is None or not f.author_commits:
        return []
    lines: list[tuple[str, str]] = []
    langs = [lang for lang, _ in f.languages[:3]]
    lang_str = _join(langs) if langs else "software"
    window = ""
    if f.author_first_date and f.author_last_date:
        window = f", {f.author_first_date} to {f.author_last_date}"

    meta = "author match is commit metadata (name/email), not verified identity"
    if f.author_commits == f.human_commits and len(f.authors) <= 1:
        text = (
            f"All {_plural(f.human_commits, 'non-merge commit')} in {f.name} "
            f"(a {lang_str} project) are recorded under the identity "
            f"'{f.author}'{window}"
        )
    else:
        share = (f"{f.author_share_pct}%"
                 if f.author_share_pct and f.author_share_pct >= 0.1 else "under 0.1%")
        text = (
            f"{f.author_commits} of {_plural(f.human_commits, 'non-merge commit')} "
            f"in {f.name} ({share}) are recorded under the identity "
            f"'{f.author}'{window}"
        )
    lines.append((text, meta))

    if f.author_fix_count and f.author_fix_count >= 3:
        lines.append((
            f"{f.author_fix_count} of the fix:-prefixed commit subjects are "
            f"recorded under '{f.author}'",
            meta + "; fix: subjects are author claims, not verified fixes",
        ))

    return lines[:max_bullets]
