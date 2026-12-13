"""Building the prompt and asking Claude for the review."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from .config import Config
from .diff_parser import FileDiff, annotate_patch
from .schemas import REVIEW_SCHEMA, Review

PROMPT_FILE = Path(__file__).parent / "prompts" / "system.md"


class ReviewError(Exception):
    """Raised when Claude's answer can't be used."""


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class PreparedPrompt:
    system: str
    user: str
    included_files: list[FileDiff] = field(default_factory=list)
    skipped_files: list[str] = field(default_factory=list)


def load_system_prompt(cfg: Config) -> str:
    template = PROMPT_FILE.read_text(encoding="utf-8")
    return (
        template.replace("{{LANGUAGE}}", cfg.language)
        .replace("{{MAX_COMMENTS}}", str(cfg.max_comments))
    )


def prepare_prompt(
    files: list[FileDiff],
    cfg: Config,
    pr_title: str = "",
    pr_body: str = "",
    rules: str | None = None,
) -> PreparedPrompt:
    """Turn the changed files into the message we send to Claude.

    Files are added until the size limit (cfg.max_diff_chars) is reached.
    Files that don't fit are listed in skipped_files and mentioned in the review.
    """
    blocks: list[str] = []
    included: list[FileDiff] = []
    skipped: list[str] = []
    used = 0
    for f in files:
        block = f"### File: {f.path} ({f.status})\n{annotate_patch(f.patch)}"
        if used + len(block) > cfg.max_diff_chars:
            skipped.append(f.path)
            continue
        blocks.append(block)
        included.append(f)
        used += len(block)

    parts = [
        "Review this pull request.",
        f"<pr_title>\n{pr_title.strip()}\n</pr_title>",
        f"<pr_description>\n{(pr_body or '').strip()[:4000]}\n</pr_description>",
    ]
    if rules and rules.strip():
        parts.append(f"<project_rules>\n{rules.strip()[:4000]}\n</project_rules>")
    parts.append("<diff>\n" + "\n\n".join(blocks) + "\n</diff>")

    return PreparedPrompt(
        system=load_system_prompt(cfg),
        user="\n\n".join(parts),
        included_files=included,
        skipped_files=skipped,
    )


def make_client(cfg: Config):
    """Create the Anthropic client. Imported here so tests don't need a key."""
    import anthropic

    # max_retries: the SDK retries automatically on network errors and overload.
    return anthropic.Anthropic(api_key=cfg.anthropic_api_key, max_retries=3, timeout=180.0)


def request_review(client, cfg: Config, prepared: PreparedPrompt) -> tuple[Review, Usage]:
    """Send the prompt to Claude and return the checked review plus token usage.

    output_config tells the API to answer with JSON that matches REVIEW_SCHEMA
    ("structured outputs"), so we never have to guess how to read the answer.
    """
    response = client.messages.create(
        model=cfg.model,
        max_tokens=cfg.max_output_tokens,
        system=prepared.system,
        messages=[{"role": "user", "content": prepared.user}],
        output_config={"format": {"type": "json_schema", "schema": REVIEW_SCHEMA}},
    )

    usage = Usage(
        input_tokens=getattr(response.usage, "input_tokens", 0) or 0,
        output_tokens=getattr(response.usage, "output_tokens", 0) or 0,
    )

    if response.stop_reason == "max_tokens":
        raise ReviewError(
            "Claude's answer was cut off because it hit the output limit. "
            "Raise REVIEW_MAX_OUTPUT_TOKENS or review a smaller pull request."
        )
    if response.stop_reason == "refusal":
        raise ReviewError("Claude declined to review this pull request.")

    text = "".join(block.text for block in response.content if block.type == "text")
    try:
        review = Review.model_validate(json.loads(text))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ReviewError(f"Claude's answer was not a valid review: {exc}") from exc
    return review, usage
