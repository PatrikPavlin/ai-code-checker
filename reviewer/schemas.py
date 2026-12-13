"""The shape of a review, checked with Pydantic.

Claude must answer in exactly this shape. Pydantic checks the answer, so the
rest of the code can trust that every field exists and has the right type.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, field_validator

Severity = Literal["critical", "warning", "suggestion"]
Category = Literal["bug", "security"]


class ReviewComment(BaseModel):
    file: str
    line: int
    severity: Severity
    category: Category
    title: str
    explanation: str
    fix: str

    # The API may return "Critical" instead of "critical", so we normalise it.
    @field_validator("severity", "category", mode="before")
    @classmethod
    def _lowercase(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value


class Review(BaseModel):
    summary: str
    comments: list[ReviewComment]


# The same shape as a JSON schema, sent to Claude with the request.
# Structured outputs need "additionalProperties": false on every object.
REVIEW_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "summary": {
            "type": "string",
            "description": "2-4 sentences: what the pull request does and the overall verdict.",
        },
        "comments": {
            "type": "array",
            "description": "Problems found in the changed code. Empty if the code looks fine.",
            "items": {
                "type": "object",
                "properties": {
                    "file": {
                        "type": "string",
                        "description": "File path exactly as written in the '### File:' header.",
                    },
                    "line": {
                        "type": "integer",
                        "description": "Line number in the new file, from the left column of the diff.",
                    },
                    "severity": {"type": "string", "enum": ["critical", "warning", "suggestion"]},
                    "category": {"type": "string", "enum": ["bug", "security"]},
                    "title": {
                        "type": "string",
                        "description": "One short sentence that names the problem.",
                    },
                    "explanation": {
                        "type": "string",
                        "description": "2-4 plain-language sentences: why it is a problem and what could happen.",
                    },
                    "fix": {
                        "type": "string",
                        "description": "A concrete fix, with a short code snippet if it helps.",
                    },
                },
                "required": ["file", "line", "severity", "category", "title", "explanation", "fix"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["summary", "comments"],
    "additionalProperties": False,
}
