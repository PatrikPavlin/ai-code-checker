"""Settings for the bot, read from environment variables.

In GitHub Actions, action.yml turns the action's inputs into these
environment variables. On your own computer they come from the .env file.

All names start with REVIEW_ so they never clash with variables your
computer already has (for example, LANGUAGE is a system variable on Linux).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_MODEL = "claude-sonnet-5-5"


class ConfigError(Exception):
    """Raised when a setting has an invalid value."""


def _read_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"{name} must be true or false, got {raw!r}")


def _read_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number, got {raw!r}") from None
    if not minimum <= value <= maximum:
        raise ConfigError(f"{name} must be between {minimum} and {maximum}, got {value}")
    return value


@dataclass(frozen=True)
class Config:
    anthropic_api_key: str
    github_token: str = ""
    model: str = DEFAULT_MODEL
    language: str = "English"
    fail_on_critical: bool = False
    max_comments: int = 10
    # About 4 characters = 1 token, so 60,000 characters is roughly 15-20k tokens.
    max_diff_chars: int = 60_000
    # Upper limit for Claude's answer. A normal review uses far less.
    max_output_tokens: int = 8_000
    rules_file: str = ".review-rules.md"


def load_config() -> Config:
    """Read every setting from the environment and check it."""
    return Config(
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", "").strip(),
        github_token=os.getenv("GITHUB_TOKEN", "").strip(),
        model=os.getenv("REVIEW_MODEL", "").strip() or DEFAULT_MODEL,
        language=os.getenv("REVIEW_LANGUAGE", "").strip() or "English",
        fail_on_critical=_read_bool("REVIEW_FAIL_ON_CRITICAL", False),
        max_comments=_read_int("REVIEW_MAX_COMMENTS", 10, 1, 50),
        max_diff_chars=_read_int("REVIEW_MAX_DIFF_CHARS", 60_000, 1_000, 400_000),
        max_output_tokens=_read_int("REVIEW_MAX_OUTPUT_TOKENS", 8_000, 1_000, 64_000),
        rules_file=os.getenv("REVIEW_RULES_FILE", ".review-rules.md").strip(),
    )
