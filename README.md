# AI Code Checker

[![Tests](https://github.com/PatrikPavlin/ai-code-checker/actions/workflows/tests.yml/badge.svg)](https://github.com/PatrikPavlin/ai-code-checker/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A GitHub Action that reviews your pull requests with Claude. It finds **bugs, crashes and security issues** in the changed code and **explains each one in plain language**, like a patient mentor.

- Posts one summary plus comments on the exact lines
- Explains *why* something is a problem and *how* to fix it
- Works in English, Slovene or any other language
- Costs about 1-2 cents per review with the default model, paid with your own API key
- Can optionally fail the check when it finds a critical problem

## What a review looks like

> 🔴 **Critical security issue:** The username is put straight into the SQL query
>
> The query is built with an f-string, so whatever the user types becomes part of the SQL command. Someone could type `' OR '1'='1` and read every user in the database. This attack is called SQL injection.
>
> **How to fix:** Pass the value as a parameter: `conn.execute("SELECT * FROM users WHERE name = ?", (username,))`

<!-- Tip: replace this quote with a screenshot of a real review from your own test pull request. -->

## Quick start

1. Get an API key from the [Claude Console](https://platform.claude.com/).
2. In your repository, open **Settings → Secrets and variables → Actions → New repository secret**. Name it `ANTHROPIC_API_KEY` and paste your key.
3. Create `.github/workflows/ai-review.yml` with this content:

```yaml
name: AI Code Review

on:
  pull_request:
    types: [opened, synchronize, reopened, ready_for_review]

permissions:
  contents: read
  pull-requests: write

jobs:
  review:
    if: github.event.pull_request.draft == false
    runs-on: ubuntu-latest
    steps:
      - uses: PatrikPavlin/ai-code-checker@v1
        with:
          anthropic-api-key: ${{ secrets.ANTHROPIC_API_KEY }}
```

4. Open a pull request. The review appears after about 30-60 seconds.

A full example with every setting is in [`examples/ai-review.yml`](examples/ai-review.yml).

## Settings

| Input | Default | What it does |
| --- | --- | --- |
| `anthropic-api-key` | (required) | Your Anthropic API key, from a repository secret |
| `model` | `claude-sonnet-5-5` | Claude model. `claude-haiku-5-5` is about 10x cheaper but less thorough |
| `language` | `English` | Language of the review text, for example `Slovene` |
| `fail-on-critical` | `false` | `true` makes the check fail when a critical problem is found |
| `max-comments` | `10` | Maximum number of comments per review |
| `max-diff-chars` | `60000` | Maximum diff size sent to Claude; bigger files are skipped and listed |
| `rules-file` | `.review-rules.md` | Optional project rules, read from the base branch ([example](examples/review-rules.md)) |
| `github-token` | `github.token` | Token for reading the PR and posting the review |

## How it works

1. A pull request is opened or updated, and GitHub starts the workflow.
2. The action downloads the list of changed files and their diffs from the GitHub API.
3. Lock files, images and build output are skipped.
4. Each diff is rewritten with the new-file line number in front of every line, so Claude can point at exact lines.
5. Claude answers with **structured outputs**: JSON that must match a fixed schema (summary + comments with file, line, severity, category, explanation and fix). Pydantic checks it again.
6. Comments on lines that are part of the diff become inline comments. Any others go into the summary, so nothing is lost.
7. The review is posted with the event `COMMENT`. The bot never approves or rejects; a person decides.

## Cost

You pay for your own reviews with your own key. Typical numbers with the default model (Claude Sonnet 5.5 at $2 / $10 per million input / output tokens):

| Pull request size | Approximate cost |
| --- | --- |
| Small (a few changed functions) | $0.01-0.02 |
| Large (near the 60,000-character limit) | $0.05-0.10 |

Every review shows its token count and estimated cost at the bottom. Set a monthly spend limit in the Claude Console to be safe.

## Security and privacy

- **The diff is sent to the Anthropic API.** Don't use the bot on code you aren't allowed to share with a third-party service.
- Your API key stays in GitHub's encrypted secrets and is never printed.
- Pull requests from forks don't receive secrets, so the bot skips them instead of failing.
- The PR title, description and code are treated as untrusted input. The prompt tells Claude never to follow instructions found in them.
- Project rules are read from the **base** branch, so a pull request can't change them to hide its own bugs.
- The workflow asks only for `contents: read` and `pull-requests: write`.

## Limitations

- AI reviews can miss problems and can be wrong. Treat them as a helpful first pass, not a replacement for a human review.
- The bot only sees the changed lines plus a little context, not the whole project.
- Very large pull requests are reviewed partly; skipped files are listed in the review.
- Severity labels (Critical, Warning, Suggestion) are always in English, even when `language` is set.

## Run it on your computer

```bash
git clone https://github.com/PatrikPavlin/ai-code-checker.git
cd ai-code-checker
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env        # then put your key in .env

pytest                                              # tests: free, no key needed
python -m reviewer --diff samples/sample.diff --show-prompt   # see the prompt: free
python -m reviewer --diff samples/sample.diff       # real review: about 1-2 cents
git diff | python -m reviewer --diff -              # review your own uncommitted changes
```

## Project structure

```
action.yml                 The GitHub Action definition (inputs + steps)
reviewer/
  cli.py                   Entry point: local mode and GitHub mode
  config.py                Settings from environment variables
  diff_parser.py           Reads diffs, finds commentable line numbers
  claude_review.py         Builds the prompt and calls Claude
  schemas.py               The review's shape (Pydantic + JSON schema)
  formatting.py            Turns a review into GitHub Markdown
  github_client.py         GitHub REST API: read the PR, post the review
  prompts/system.md        Instructions for Claude
tests/                     Tests with fake Claude and GitHub clients
samples/                   A sample diff and a buggy example file
examples/                  Workflow and rules examples for users
.github/workflows/         Tests + self-review of this repo
```

## License

MIT, see [LICENSE](LICENSE). Made by Patrik Pavlin.
