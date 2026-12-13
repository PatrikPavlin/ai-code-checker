"""Turning a review into the Markdown that appears on GitHub."""

from __future__ import annotations

from .claude_review import Usage
from .diff_parser import FileDiff, commentable_lines
from .schemas import Review, ReviewComment

SEVERITY_ORDER = {"critical": 0, "warning": 1, "suggestion": 2}
SEVERITY_ICON = {"critical": "🔴", "warning": "🟠", "suggestion": "🔵"}
CATEGORY_LABEL = {"bug": "bug", "security": "security issue"}

# USD per million tokens (input, output). Prices change: check
# https://platform.claude.com/docs/en/about-claude/pricing and update this table.
# Haiku 5.5 costs 5x more for prompts over 100,000 tokens; our default size
# limit keeps prompts far below that.
PRICES_PER_MILLION = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-fable-5-2": (8.00, 40.00),
}


def estimate_cost(model: str, usage: Usage) -> float | None:
    prices = PRICES_PER_MILLION.get(model)
    if prices is None:
        return None
    input_price, output_price = prices
    return (usage.input_tokens * input_price + usage.output_tokens * output_price) / 1_000_000


def place_comments(
    comments: list[ReviewComment], files: list[FileDiff], max_comments: int
) -> tuple[list[ReviewComment], list[ReviewComment]]:
    """Sort by severity, keep at most max_comments, and split them into:

    - inline: the line is part of the diff, so GitHub accepts a comment there
    - leftovers: the line isn't in the diff (or the path is wrong), so the
      comment goes into the summary instead of being lost
    """
    valid = {f.path: commentable_lines(f.patch) for f in files}
    ordered = sorted(comments, key=lambda c: SEVERITY_ORDER[c.severity])[:max_comments]
    inline, leftovers = [], []
    for comment in ordered:
        if comment.line in valid.get(comment.file, set()):
            inline.append(comment)
        else:
            leftovers.append(comment)
    return inline, leftovers


def _label(comment: ReviewComment) -> str:
    return (
        f"{SEVERITY_ICON[comment.severity]} **{comment.severity.capitalize()} "
        f"{CATEGORY_LABEL[comment.category]}:** {comment.title}"
    )


def format_comment_body(comment: ReviewComment) -> str:
    """The text of one inline comment."""
    parts = [_label(comment), "", comment.explanation.strip()]
    fix = comment.fix.strip()
    if fix:
        # A code block must start on its own line, or GitHub squashes it into one line.
        separator = "\n\n" if "```" in fix else " "
        parts += ["", f"**How to fix:**{separator}{fix}"]
    return "\n".join(parts)


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def format_review_body(
    review: Review,
    inline: list[ReviewComment],
    leftovers: list[ReviewComment],
    skipped_files: list[str],
    model: str,
    usage: Usage,
) -> str:
    """The main review text that appears at the top of the review on GitHub."""
    shown = inline + leftovers
    counts = {s: sum(1 for c in shown if c.severity == s) for s in SEVERITY_ORDER}

    lines = ["## AI Code Checker", "", review.summary.strip(), ""]
    if shown:
        lines.append(
            f"**Found:** {_plural(counts['critical'], 'critical problem')} · "
            f"{_plural(counts['warning'], 'warning')} · "
            f"{_plural(counts['suggestion'], 'suggestion')}"
        )
        if inline:
            lines.append("See the comments on the changed lines below.")
    else:
        lines.append("**No problems found** in the changed code.")

    if leftovers:
        lines += ["", "### Other findings", "These could not be attached to a changed line:", ""]
        for c in leftovers:
            lines.append(f"- {_label(c)} (`{c.file}`, line {c.line})")
            lines.append(f"  {c.explanation.strip()}")
            if c.fix.strip():
                lines.append(f"  **How to fix:** {c.fix.strip()}")

    if skipped_files:
        lines += [
            "",
            f"<details><summary>Not reviewed because the diff was too large: "
            f"{_plural(len(skipped_files), 'file')}</summary>",
            "",
        ]
        lines += [f"- `{path}`" for path in skipped_files]
        lines += ["", "</details>"]

    cost = estimate_cost(model, usage)
    cost_text = f" · about ${cost:.3f}" if cost is not None else ""
    lines += [
        "",
        "---",
        f"<sub>Model: {model} · Tokens: {usage.input_tokens:,} in / {usage.output_tokens:,} out"
        f"{cost_text} · AI reviews can be wrong, so a person should still check.</sub>",
    ]
    return "\n".join(lines)
