# shipfolio

Honest, evidence-backed project summaries from a git repository.

Project write-ups go wrong in predictable ways: numbers get rounded up, a
teammate's work quietly becomes "yours", and nobody can check any of it.
`shipfolio` reads a local git repository and reports **only what the history
and file tree actually record** - and names the source of every number.

- **Project summary first.** Languages, declared frameworks, test-suite size,
  docs/CI/license, activity window, author count.
- **Contribution lines are commit metadata, nothing more.** With `--author`,
  shipfolio shows which commits are recorded under one identity - and says
  plainly that this is name/email metadata, **not verified identity**. On a
  multi-author repo without `--author`, contribution lines are **withheld**
  so nobody else's work is attributed to you.
- **No achievement claims.** shipfolio never says anyone built, wrote or
  delivered anything: recorded authorship does not prove it (imported or
  squashed code can predate the history), and impact, performance, user or
  business metrics are not in git history at all. Feature areas from `feat:`
  messages are labeled *author claims, unverified*.
- **Clean counts.** Merge commits are never counted. Bot accounts (dependabot,
  renovate, ...) are excluded from author counts. Revert commits are reported
  separately. An `--author` string matching several identities is flagged as
  ambiguous instead of merging them.
- **Private, offline, read-only.** No API keys, no network calls, no uploads.
  Only read-only git plumbing (`rev-parse`, `rev-list`, `log`, `ls-files -z`,
  `config --get`) is used - repository hooks never run, symlinks and `..`
  paths are refused, file reads are truly capped, and control characters in
  commit text are stripped before anything is printed.

## Install

Requires Python 3.10+ and the `git` binary. No other dependencies.

```bash
git clone https://github.com/areebaf29/shipfolio.git
cd shipfolio
pip install .
```

Or run it without installing, from the cloned directory:

```bash
python -m shipfolio /path/to/your/repo
```

## Usage

```bash
shipfolio /path/to/repo                          # measured project summary
shipfolio /path/to/repo --author you@example.com # + commits recorded under that identity
shipfolio /path/to/repo --evidence               # show where each number came from
shipfolio /path/to/repo --facts                  # raw measured facts
shipfolio /path/to/repo --max-commits 50000      # widen the history window
shipfolio /path/to/repo --json                   # machine-readable output
shipfolio /path/to/repo --md                     # Markdown, ready to paste
```

`--author` is a literal, case-insensitive match on your exact commit email
(`git config user.email`) or full author name - never a regex, never a
partial match. If one name maps to several emails, shipfolio lists the
identities and stops instead of guessing.

## Real output

On a small single-author project (a demo repo with 8 commits):

```
$ shipfolio /tmp/stockpredictor --author demo@example.com --evidence

Project summary: stockpredictor
(all facts measured from this repository; nothing estimated)

* stockpredictor is a Python project using Matplotlib, pandas, pytest and scikit-learn, with 8 non-merge commits from 1 author (2026-06-02 to 2026-08-01).
* The repository contains 3 test definitions (pytest) in 2 files (static count, not a test run).
* Includes README.
* Feature areas named in commit messages (author claims, unverified): add backtest metrics; train random forest model; load and clean price data.

Recorded under one identity
(commit metadata only, not verified identity; review before pasting anywhere)

* All 8 non-merge commits in stockpredictor (a Python project) are recorded under the identity 'demo@example.com', 2026-06-02 to 2026-08-01
    [evidence: author match is commit metadata (name/email), not verified identity]
```

On a large multi-author project (`psf/requests`), contribution lines are
refused until you name one identity:

```
$ shipfolio /tmp/requests

* requests is a Python, CSS and HTML project using pytest, with 4818 non-merge commits from 794 authors (2011-02-13 to 2026-10-26).
* Bot accounts (excluded from author counts): 49699333+dependabot[bot]@users.noreply.github.com.
* The repository contains 347 test definitions (pytest) in 9 files (static count, not a test run).
* Includes README, CI configuration and license.
* 52 revert commits present; excluded from topic counts.

This repository has 794 authors. Contribution lines are withheld so other people's work is not attributed to you.
Rerun with --author <your-commit-email> to see commits recorded under one identity.
```

## What it reports - and what it never claims

| Reported (with source) | Never claimed |
| --- | --- |
| Non-merge commit counts and date windows (`git log`) | That anyone built, wrote or delivered anything |
| Commits recorded under one identity (metadata) | Verified identity, skill, impact or performance |
| Languages by tracked-file count | Business or user metrics (revenue, downloads, users) |
| Frameworks from declared dependencies | Verified features (feat: topics are labeled unverified) |
| Test definitions counted in test files | Test pass/fail (counts are static, no test run) |

## Limits

- Squash-merged or rebased histories show fewer commits than the work took.
- Recorded authorship does not prove authorship: imported or vendored code
  carries the committer's identity.
- Language detection counts files, not bytes.
- History is read in a window of 20,000 commits by default; truncation is
  always reported, and `--max-commits` widens the window.
- Shallow clones (`--depth`) undercount history.
- Nothing here estimates impact. Numbers from a git log say how much was
  recorded, never how much it mattered.

## Development

```bash
python -m pytest -q   # 51 tests, run against throwaway git repos
```

The test suite covers merge exclusion, bot filtering, reverts, literal
author matching and ambiguity, control-character sanitization, Markdown
escaping, symlink and `..` path refusal, read-size caps, newline filenames,
history truncation, binary/large trees, untrusted hooks/config, non-UTF-8
commit metadata, subjects that contain the log field separator, and revert names
that only look like reverts.
Issues and pull requests are welcome.

## License

MIT - see [LICENSE](LICENSE).
