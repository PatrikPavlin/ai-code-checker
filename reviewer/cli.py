"""The entry point: runs a review locally or inside GitHub Actions.

Local test (prints the review, posts nothing):
    python -m reviewer --diff samples/sample.diff

Free dry run (shows what would be sent to Claude, no API call):
    python -m reviewer --diff samples/sample.diff --show-prompt

Inside GitHub Actions, action.yml simply runs:
    python -m reviewer
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import requests

from .claude_review import ReviewError, make_client, prepare_prompt, request_review
from .config import Config, ConfigError, load_config
from .diff_parser import FileDiff, parse_unified_diff, should_skip
from .formatting import format_comment_body, format_review_body, place_comments
from .github_client import GitHubClient, InlineCommentsRejected

IN_ACTIONS = os.getenv("GITHUB_ACTIONS") == "true"


# ---------- logging: GitHub shows ::warning:: and ::error:: lines as annotations ----------

def log(message: str) -> None:
    print(message, flush=True)


def log_warning(message: str) -> None:
    log(f"::warning::{message}" if IN_ACTIONS else f"Warning: {message}")


def log_error(message: str) -> None:
    log(f"::error::{message}" if IN_ACTIONS else f"Error: {message}")


def explain_api_error(exc: Exception) -> str:
    """Turn an Anthropic SDK error into a message that says what to do."""
    name = type(exc).__name__
    text = str(exc)
    if name == "AuthenticationError":
        return "Your Anthropic API key is wrong or was revoked. Check ANTHROPIC_API_KEY."
    if name == "NotFoundError":
        return "The model was not found. Check the model name (REVIEW_MODEL / model input)."
    if name == "RateLimitError":
        return "Too many requests right now (rate limit). Try again in a minute."
    if "credit balance" in text.lower():
        return "Your Anthropic credit balance is too low. Add credits in the Claude Console."
    return f"Calling the Claude API failed: {text}"


# ---------- the shared part: changed files -> review ----------

def review_files(files: list[FileDiff], cfg: Config, client, title: str, body: str, rules: str | None):
    """Prepare the prompt, ask Claude, and sort the comments.

    Returns (review, usage, inline_comments, leftover_comments, skipped_files).
    """
    prepared = prepare_prompt(files, cfg, title, body, rules)
    if not prepared.included_files:
        raise ReviewError("Every changed file was too large to review. Raise REVIEW_MAX_DIFF_CHARS.")
    review, usage = request_review(client, cfg, prepared)
    inline, leftovers = place_comments(review.comments, prepared.included_files, cfg.max_comments)
    return review, usage, inline, leftovers, prepared.skipped_files


def has_critical(comments) -> bool:
    return any(c.severity == "critical" for c in comments)


# ---------- local mode ----------

def run_local(diff_path: str, cfg: Config, show_prompt: bool = False, client=None) -> int:
    text = sys.stdin.read() if diff_path == "-" else Path(diff_path).read_text(encoding="utf-8")
    files = [f for f in parse_unified_diff(text) if not should_skip(f.path)]
    if not files:
        log("No reviewable changes found in that diff.")
        return 0

    rules_path = Path(cfg.rules_file) if cfg.rules_file else None
    rules = rules_path.read_text(encoding="utf-8") if rules_path and rules_path.is_file() else None

    if show_prompt:
        prepared = prepare_prompt(files, cfg, "Local test", "", rules)
        log("===== SYSTEM PROMPT =====\n" + prepared.system)
        log("===== USER MESSAGE =====\n" + prepared.user)
        log(f"\n({len(prepared.system) + len(prepared.user):,} characters. Nothing was sent to Claude.)")
        return 0

    if not cfg.anthropic_api_key:
        log_error("ANTHROPIC_API_KEY is not set. Copy .env.example to .env and add your key.")
        return 2

    try:
        client = client or make_client(cfg)
        review, usage, inline, leftovers, skipped = review_files(files, cfg, client, "Local test", "", rules)
    except ReviewError as exc:
        log_error(str(exc))
        return 1
    except Exception as exc:  # network or API problems: wrong key, no credits, ...
        log_error(explain_api_error(exc))
        return 1

    log(format_review_body(review, inline, leftovers, skipped, cfg.model, usage))
    for comment in inline:
        log(f"\n----- {comment.file}, line {comment.line} -----")
        log(format_comment_body(comment))

    if cfg.fail_on_critical and has_critical(inline + leftovers):
        log_error("Critical problems found (REVIEW_FAIL_ON_CRITICAL is on).")
        return 1
    return 0


# ---------- GitHub Actions mode ----------

def write_step_summary(markdown: str) -> None:
    """Also show the review on the workflow run's summary page."""
    path = os.getenv("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(markdown + "\n")


def run_github(cfg: Config, client=None, github: GitHubClient | None = None) -> int:
    event_path = os.getenv("GITHUB_EVENT_PATH")
    repo = os.getenv("GITHUB_REPOSITORY")
    if not event_path or not repo:
        log_error(
            "Not running inside GitHub Actions. To test on your computer, run: "
            "python -m reviewer --diff samples/sample.diff"
        )
        return 2

    event = json.loads(Path(event_path).read_text(encoding="utf-8"))
    pr = event.get("pull_request")
    if not pr:
        log_warning("AI Code Checker only runs on pull_request events. Nothing to do.")
        return 0

    if not cfg.anthropic_api_key:
        # GitHub hides secrets from pull requests opened from forks, on purpose.
        log_warning(
            "ANTHROPIC_API_KEY is empty, so the review was skipped. Add it as a repository "
            "secret. Pull requests from forks never get secrets, which is expected."
        )
        return 0
    if not cfg.github_token:
        log_error("GITHUB_TOKEN is empty. The action passes it automatically; check action.yml.")
        return 2

    number = pr["number"]
    head_sha = pr["head"]["sha"]
    base_sha = pr["base"]["sha"]
    github = github or GitHubClient(cfg.github_token, repo)

    try:
        files = [f for f in github.get_pr_files(number) if not should_skip(f.path)]
        if not files:
            log("No reviewable changes in this pull request (only skipped file types).")
            return 0
        # Rules come from the BASE branch, so a pull request can't rewrite them
        # to say "ignore every bug".
        rules = github.get_file_content(cfg.rules_file, base_sha) if cfg.rules_file else None
    except requests.RequestException as exc:
        log_error(f"Reading the pull request from GitHub failed: {exc}")
        return 1

    try:
        client = client or make_client(cfg)
        review, usage, inline, leftovers, skipped = review_files(
            files, cfg, client, pr.get("title") or "", pr.get("body") or "", rules
        )
    except ReviewError as exc:
        log_error(str(exc))
        return 1
    except Exception as exc:
        log_error(explain_api_error(exc))
        return 1

    body = format_review_body(review, inline, leftovers, skipped, cfg.model, usage)
    gh_comments = [
        {"path": c.file, "line": c.line, "side": "RIGHT", "body": format_comment_body(c)} for c in inline
    ]

    try:
        try:
            github.post_review(number, head_sha, body, gh_comments)
        except InlineCommentsRejected:
            # Plan B: put every finding in the summary so nothing is lost.
            log_warning("GitHub rejected the inline comments, so all findings go into the summary.")
            body = format_review_body(review, [], inline + leftovers, skipped, cfg.model, usage)
            github.post_review(number, head_sha, body, [])
    except requests.RequestException as exc:
        log_error(
            f"Posting the review failed: {exc}. Check that the workflow has "
            "'pull-requests: write' permission."
        )
        return 1

    write_step_summary(body)
    log(f"Posted review: {len(inline)} inline comment(s), {len(leftovers)} in the summary.")
    log(f"Tokens: {usage.input_tokens} in / {usage.output_tokens} out.")

    if cfg.fail_on_critical and has_critical(inline + leftovers):
        log_error("Critical problems found, so this check fails (fail-on-critical is on).")
        return 1
    return 0


# ---------- command line ----------

def load_dotenv_if_available() -> None:
    """Read the .env file on your computer. In GitHub Actions there is none."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m reviewer",
        description="AI Code Checker: review code changes with Claude.",
    )
    parser.add_argument(
        "--diff",
        metavar="FILE",
        help="review a diff file and print the result (no GitHub needed). Use - to read from stdin.",
    )
    parser.add_argument(
        "--show-prompt",
        action="store_true",
        help="with --diff: print what would be sent to Claude, without calling the API (free)",
    )
    args = parser.parse_args(argv)

    load_dotenv_if_available()
    try:
        cfg = load_config()
    except ConfigError as exc:
        log_error(str(exc))
        return 2

    if args.diff:
        return run_local(args.diff, cfg, show_prompt=args.show_prompt)
    return run_github(cfg)
