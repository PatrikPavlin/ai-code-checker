"""Reading diffs: which lines changed, and on which lines GitHub allows comments.

A diff (or "patch") shows what changed in a file. Each change block starts
with a "hunk header" like:

    @@ -10,6 +10,8 @@

which means "old file from line 10, 6 lines / new file from line 10, 8 lines".
Then every line starts with one marker:

    " "  unchanged (context) line   -> exists in the new file
    "+"  added line                 -> exists in the new file
    "-"  removed line               -> only in the old file

GitHub only accepts inline comments on lines that exist in the new file AND
appear in the diff. This module works out those line numbers, and writes the
diff with line numbers in front so Claude can point at the right line.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

# Files that are generated or not code: reviewing them wastes tokens.
SKIP_FILE_NAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "pipfile.lock",
    "uv.lock",
    "cargo.lock",
    "composer.lock",
    "go.sum",
}
SKIP_SUFFIXES = (
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp", ".pdf",
    ".zip", ".gz", ".mp3", ".mp4", ".woff", ".woff2", ".ttf",
    ".min.js", ".min.css", ".map", ".lock",
)
SKIP_FOLDERS = ("node_modules/", "dist/", "build/", "vendor/", ".venv/", "__pycache__/")


@dataclass(frozen=True)
class FileDiff:
    path: str
    patch: str
    status: str = "modified"


def should_skip(path: str) -> bool:
    """True for lock files, images, build output and other files not worth reviewing."""
    lowered = path.lower()
    name = lowered.rsplit("/", 1)[-1]
    if name in SKIP_FILE_NAMES or lowered.endswith(SKIP_SUFFIXES):
        return True
    return any(f"/{folder}" in f"/{lowered}" for folder in SKIP_FOLDERS)


def _walk_patch(patch: str):
    """Yield (new_line_number or None, marker, text) for every line of a patch.

    Hunk headers are yielded with marker "@".
    """
    new_line = 0
    in_hunk = False
    for raw in patch.splitlines():
        header = HUNK_HEADER.match(raw)
        if header:
            new_line = int(header.group(3))
            in_hunk = True
            yield None, "@", raw
            continue
        if not in_hunk or raw.startswith("\\"):
            # "\ No newline at end of file" is a note, not a line of code.
            continue
        marker = raw[:1] or " "  # an empty line inside a hunk is an empty context line
        text = raw[1:]
        if marker == "-":
            yield None, "-", text
        elif marker in {"+", " "}:
            yield new_line, marker, text
            new_line += 1


def commentable_lines(patch: str) -> set[int]:
    """Line numbers in the new file that GitHub accepts inline comments on."""
    return {number for number, marker, _ in _walk_patch(patch) if number is not None}


def annotate_patch(patch: str) -> str:
    """Write the patch with the new-file line number in front of every line.

        @@ -1,3 +1,4 @@
            1 |  import os
            2 | +import sys
              | -import json
    """
    out = []
    for number, marker, text in _walk_patch(patch):
        if marker == "@":
            out.append(text)
        elif number is None:
            out.append(f"{'':>5} | {marker}{text}")
        else:
            out.append(f"{number:>5} | {marker}{text}")
    return "\n".join(out)


def parse_unified_diff(text: str) -> list[FileDiff]:
    """Split the output of `git diff` into one FileDiff per changed file.

    Deleted files and binary files (no line changes) are left out.
    """
    files: list[FileDiff] = []
    current: dict | None = None

    def flush() -> None:
        if current and current["path"] and current["status"] != "removed" and current["lines"]:
            files.append(FileDiff(current["path"], "\n".join(current["lines"]), current["status"]))

    for line in text.splitlines():
        if line.startswith("diff --git "):
            flush()
            match = re.match(r"diff --git a/(.+?) b/(.+)$", line)
            current = {"path": match.group(2) if match else "", "status": "modified", "lines": []}
            continue
        if current is None:
            if not line.startswith("--- "):
                continue  # text before the first file (e.g. a commit message)
            current = {"path": "", "status": "modified", "lines": []}  # plain `diff -u` output

        if current["lines"]:  # already inside the hunks of this file
            current["lines"].append(line)
            continue

        # Still in the file header, before the first hunk.
        if line.startswith("@@"):
            current["lines"].append(line)
        elif line.startswith("new file mode"):
            current["status"] = "added"
        elif line.startswith("deleted file mode"):
            current["status"] = "removed"
        elif line.startswith("--- ") and line[4:].strip() == "/dev/null":
            current["status"] = "added"
        elif line.startswith("+++ "):
            target = line[4:].strip()
            if target == "/dev/null":
                current["status"] = "removed"
            else:
                current["path"] = target[2:] if target.startswith("b/") else target

    flush()
    return files
