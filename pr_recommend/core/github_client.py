"""Lightweight GitHub REST client helpers."""
from __future__ import annotations

from typing import Dict, List, Optional
from urllib.parse import urlparse

import requests

from .config import get_config


class GitHubAPIError(RuntimeError):
    """Raised when the GitHub API request fails."""


def fetch_closed_prs(
    repo: str,
    limit: int = 1000,
    since: Optional[str] = None,
) -> List[Dict]:
    """Fetch closed pull requests for a repository.

    Args:
        repo: ``owner/name`` identifier.
        limit: Maximum number of pull requests to return.
        since: Optional ISO timestamp; PRs merged or updated before this are skipped.

    Returns:
        List of GitHub pull request payloads as dictionaries.
    """

    owner, name = _split_repo(repo)
    session = _get_session()
    config = get_config()

    results: List[Dict] = []
    page = 1

    while len(results) < limit:
        params = {
            "state": "closed",
            "sort": "updated",
            "direction": "desc",
            "per_page": min(100, limit - len(results)),
            "page": page,
        }

        response = session.get(
            f"{config.github_api_url}/repos/{owner}/{name}/pulls",
            params=params,
            timeout=config.request_timeout,
        )
        if response.status_code != 200:
            raise GitHubAPIError(_format_error(response))

        pulled = response.json()
        if not pulled:
            break

        for pr in pulled:
            if since and not _is_after(pr.get("merged_at") or pr.get("updated_at"), since):
                continue
            results.append(pr)
            if len(results) >= limit:
                break

        page += 1

    return results


def fetch_pr_details(url: str) -> Dict:
    """Fetch detailed information for a pull request specified by its HTML URL."""
    owner, repo, number = _parse_pr_url(url)
    session = _get_session()
    config = get_config()

    pr_resp = session.get(
        f"{config.github_api_url}/repos/{owner}/{repo}/pulls/{number}",
        timeout=config.request_timeout,
    )
    if pr_resp.status_code != 200:
        raise GitHubAPIError(_format_error(pr_resp))

    files_resp = session.get(
        f"{config.github_api_url}/repos/{owner}/{repo}/pulls/{number}/files",
        timeout=config.request_timeout,
    )
    if files_resp.status_code != 200:
        raise GitHubAPIError(_format_error(files_resp))

    pr_body = pr_resp.json()
    pr_body["files"] = files_resp.json()
    return pr_body


# Internal helpers -----------------------------------------------------------------


def _get_session() -> requests.Session:
    config = get_config()
    session = requests.Session()
    session.headers.update(
        {
            "Accept": "application/vnd.github+json",
            "User-Agent": "pr-recommend-tool",
        }
    )
    if config.github_token:
        session.headers["Authorization"] = f"Bearer {config.github_token}"
    return session


def _split_repo(repo: str) -> tuple[str, str]:
    if "/" not in repo:
        raise ValueError("Repository must be in 'owner/name' format")
    owner, name = repo.split("/", 1)
    if not owner or not name:
        raise ValueError("Repository must include both owner and name")
    return owner, name


def _parse_pr_url(url: str) -> tuple[str, str, str]:
    parsed = urlparse(url)
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 4 or parts[-2] not in {"pull", "pulls"}:
        raise ValueError("Pull request URL must match https://github.com/<owner>/<repo>/pull/<number>")
    owner, repo, _, number = parts[-4], parts[-3], parts[-2], parts[-1]
    return owner, repo, number


def _format_error(response: requests.Response) -> str:
    try:
        details = response.json()
    except ValueError:  # pragma: no cover - defensive guard
        details = response.text
    return (
        f"GitHub API error {response.status_code}: {details}"
    )


def _is_after(candidate: Optional[str], threshold: str) -> bool:
    if candidate is None:
        return False
    return _coerce_timestamp(candidate) > _coerce_timestamp(threshold)


def _coerce_timestamp(value: str) -> float:
    # The GitHub API uses ISO8601 with Zulu timezone; replace to keep things simple.
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    from datetime import datetime

    return datetime.fromisoformat(value).timestamp()


__all__ = ["fetch_closed_prs", "fetch_pr_details", "GitHubAPIError"]
