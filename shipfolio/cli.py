"""Command-line interface for shipfolio."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .facts import build_facts
from .gitlog import (
    ShipfolioError,
    ensure_repo,
    match_author,
    read_commits,
    total_non_merge_commits,
)
from .report import contribution_facts, project_summary

_MD_SPECIALS = ("\\", "`", "*", "_", "[", "]", "<", ">", "&")


def md_escape(text: str) -> str:
    """Escape Markdown/HTML specials in untrusted text for --md output."""
    out = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    for ch in ("\\", "`", "*", "_", "[", "]"):
        out = out.replace(ch, "\\" + ch)
    return out


def _print_facts(facts, as_json: bool, ambiguous: list[str] | None = None) -> None:
    ambiguous = ambiguous or []
    if as_json:
        data = facts.to_dict()
        data["ambiguous_author_match"] = ambiguous
        print(json.dumps(data, indent=2))
        return
    print(f"Repository:  {facts.name}")
    print(f"Commits:     {facts.commits} non-merge loaded "
          f"({facts.total_commits} total, {facts.human_commits} by humans in window, "
          f"{len(facts.bot_authors)} bot accounts excluded from author counts)")
    print(f"Window:      {facts.evidence.get('commit_window', 'n/a')}")
    print(f"Authors:     {len(facts.authors)} ({', '.join(facts.authors[:5])})")
    print(f"Languages:   {', '.join(f'{l} ({n})' for l, n in facts.languages) or 'none detected'}")
    print(f"Frameworks:  {', '.join(facts.frameworks) or 'none detected'}")
    print(f"Feature topics: {len(facts.feature_topics)} (feat: subjects, unverified)")
    print(f"Tests:       {facts.test_functions} test definitions in {facts.test_files} files (static count)")
    print(f"Docs/CI:     README={'yes' if facts.has_readme else 'no'}, "
          f"CI={'yes' if facts.has_ci else 'no'}, license={'yes' if facts.has_license else 'no'}")
    if facts.author:
        # A share of zero human commits is not 0% or None%: it is undefined,
        # and printing either reads as a measured number.
        share = (f"{facts.author_share_pct}% of human commits in window"
                 if facts.author_share_pct is not None else "no human commits in window")
        window = (f"{facts.author_first_date} to {facts.author_last_date}"
                  if facts.author_first_date else "no commits in window")
        print(f"Identity {facts.author}: {facts.author_commits} commits "
              f"({share}), {window} "
              f"(commit metadata, not verified identity)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="shipfolio",
        description="Evidence-backed project summary from a git repository. "
                    "Repository facts are measured, never invented; contribution "
                    "lines are commit metadata only, never verified identity.",
    )
    parser.add_argument("repo", help="path to a local git repository")
    parser.add_argument("--author",
                        help="your exact commit email or full author name (literal match, "
                             "no regex); shows commits recorded under that identity - "
                             "metadata, not verified identity")
    parser.add_argument("--json", action="store_true", help="machine-readable JSON output")
    parser.add_argument("--md", action="store_true", help="Markdown output instead of plain text")
    parser.add_argument("--evidence", action="store_true",
                        help="show where each line's numbers came from")
    parser.add_argument("--facts", action="store_true", help="print the measured facts, not the summary")
    parser.add_argument("--max-bullets", type=int, default=6, help="cap on contribution lines (default 6)")
    parser.add_argument("--max-commits", type=int, default=20000,
                        help="history window size (default 20000); truncation is always reported")
    args = parser.parse_args(argv)

    if args.max_commits < 1:
        print("shipfolio: --max-commits must be a positive integer", file=sys.stderr)
        return 2

    if args.max_bullets < 1:
        # Without this a cap of 0 silently prints no contribution lines at all.
        print("shipfolio: --max-bullets must be a positive integer", file=sys.stderr)
        return 2

    try:
        repo = ensure_repo(Path(args.repo))
        commits = read_commits(repo, max_count=args.max_commits)
        total = total_non_merge_commits(repo) if commits else 0
    except ShipfolioError as exc:
        print(f"shipfolio: {exc}", file=sys.stderr)
        return 2

    author_commits = match_author(commits, args.author) if args.author else None
    matched: list[str] = []
    ambiguous: list[str] = []
    if args.author is not None:
        matched = sorted({c.author_email for c in author_commits or [] if c.author_email})
        if len(matched) > 1:
            ambiguous = matched

    facts = build_facts(
        repo, commits,
        author_commits=None if ambiguous else author_commits,
        author=args.author if (args.author and not ambiguous) else None,
        total_commits=total,
    )
    if len(matched) == 1:
        facts.author = matched[0]  # show the resolved identity, not the query string

    if args.facts:
        _print_facts(facts, args.json, ambiguous)
        if ambiguous and not args.json:
            print(f"note: --author {args.author!r} matches {len(ambiguous)} distinct "
                  f"identities; author fields above are unset.")
        return 0

    summary = project_summary(facts)
    if not summary:
        print(f"shipfolio: {facts.name} has no commits to summarise yet.", file=sys.stderr)
        return 1

    lines = [] if ambiguous else contribution_facts(facts, max_bullets=args.max_bullets)
    withheld = args.author is None and len(facts.authors) > 1

    if args.json:
        print(json.dumps({
            "repository": facts.name,
            "total_commits": facts.total_commits,
            "truncated": facts.truncated,
            "summary": summary,
            "contribution_facts": [{"text": t, "evidence": e} for t, e in lines],
            "withheld": withheld,
            "ambiguous_author_match": ambiguous,
        }, indent=2))
        return 0

    esc = md_escape if args.md else (lambda s: s)
    bullet = "-" if args.md else "*"
    heading = f"## Project summary: {esc(facts.name)}" if args.md else f"Project summary: {facts.name}"
    print(heading)
    if not args.md:
        print("(all facts measured from this repository; nothing estimated)")
    print()
    for line in summary:
        print(f"{bullet} {esc(line)}")

    print()
    if lines:
        sub = "### Recorded under one identity" if args.md else "Recorded under one identity"
        print(sub)
        if not args.md:
            print("(commit metadata only, not verified identity; review before pasting anywhere)")
        print()
        for text, ev in lines:
            print(f"{bullet} {esc(text)}")
            if args.evidence:
                note = f"  - *evidence: {esc(ev)}*" if args.md else f"    [evidence: {ev}]"
                print(note)
    elif ambiguous:
        print(f"--author {args.author!r} matches {len(ambiguous)} distinct identities:")
        for email in ambiguous[:5]:
            print(f"{bullet} {esc(email)}")
        print("Rerun with the exact commit email (git config user.email) to pick one.")
    elif withheld:
        print(f"This repository has {len(facts.authors)} authors. Contribution lines are "
              f"withheld so other people's work is not attributed to you.")
        print("Rerun with --author <your-commit-email> to see commits recorded under one identity.")
    elif args.author:
        if facts.authors:
            known = ", ".join(facts.authors[:5])
            if len(facts.authors) > 5:
                known += f" and {len(facts.authors) - 5} more"
        else:
            known = "none"
        print(f"No commits matched --author {args.author!r} "
              f"(exact email or full name). Known author emails: {known}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
