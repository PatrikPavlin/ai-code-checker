"""Talking to GitHub: reading a pull request's changes and posting the review.

Uses GitHub's REST API with the token GitHub Actions gives every workflow run.
"""

from __future__ import annotations

from urllib.parse import quote

import requests

from .diff_parser import FileDiff

API_URL = "https://api.github.com"


class InlineCommentsRejected(Exception):
    """GitHub refused the inline comments (usually a line that isn't in the diff)."""


class GitHubClient:
    def __init__(self, token: str, repo: str, session: requests.Session | None = None):
        self.repo = repo  # "owner/name", for example "PatrikPavlin/ai-code-checker"
        self.session = session or requests.Session()
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ai-code-checker",
        }

    def get_pr_files(self, pr_number: int) -> list[FileDiff]:
        """All changed files of a pull request, with their patches.

        GitHub returns at most 100 files per page, so we ask page by page.
        Deleted files and files without a patch (binary or very large) are left out.
        """
        files: list[FileDiff] = []
        page = 1
        while True:
            response = self.session.get(
                f"{API_URL}/repos/{self.repo}/pulls/{pr_number}/files",
                headers=self.headers,
                params={"per_page": 100, "page": page},
                timeout=30,
            )
            response.raise_for_status()
            batch = response.json()
            for item in batch:
                if item.get("status") == "removed" or not item.get("patch"):
                    continue
                files.append(FileDiff(item["filename"], item["patch"], item.get("status", "modified")))
            if len(batch) < 100:
                return files
            page += 1

    def get_file_content(self, path: str, ref: str) -> str | None:
        """Text of one file at a given commit, or None if it doesn't exist."""
        response = self.session.get(
            f"{API_URL}/repos/{self.repo}/contents/{quote(path)}",
            headers={**self.headers, "Accept": "application/vnd.github.raw+json"},
            params={"ref": ref},
            timeout=30,
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.text

    def post_review(self, pr_number: int, commit_id: str, body: str, comments: list[dict]) -> None:
        """Post one review: the summary plus inline comments on specific lines.

        event "COMMENT" means the review only comments. It never approves or
        requests changes, so a person always makes the final decision.
        """
        response = self.session.post(
            f"{API_URL}/repos/{self.repo}/pulls/{pr_number}/reviews",
            headers=self.headers,
            json={"commit_id": commit_id, "body": body, "event": "COMMENT", "comments": comments},
            timeout=30,
        )
        if response.status_code == 422 and comments:
            raise InlineCommentsRejected(response.text)
        response.raise_for_status()
