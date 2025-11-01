"""Sync utilities for keeping the local index fresh."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, Optional

from .config import get_config, get_repo_db_path
from .github_client import fetch_closed_prs
from .indexer import index_prs


def sync_latest(
    repo: str,
    limit: int | None = None,
    progress_callback: Callable[..., None] | None = None,
    force: bool = False,
) -> Dict:
    """Fetch and index the latest pull requests for a repository."""
    owner, name = _split_repo(repo)

    repo_path = get_repo_db_path(owner, name)
    metadata_path = repo_path / "metadata.json"
    if force:
        summaries_path = repo_path / "summaries.yaml"
        if summaries_path.exists():
            summaries_path.unlink()
    metadata = {} if force else _read_metadata(metadata_path)

    since = None if force else metadata.get("last_synced_at")
    if limit is None:
        limit = get_config().fetch_limit

    if progress_callback:
        progress_callback("fetch_start", repo=repo, limit=limit, since=since)

    prs = fetch_closed_prs(repo, limit=limit, since=since)

    if progress_callback:
        progress_callback("fetch_complete", repo=repo, fetched=len(prs))
        progress_callback("start", total=len(prs))

    if prs:
        index_prs(repo, prs, progress_callback=progress_callback)
        last_seen = _latest_timestamp(prs)
        metadata["last_synced_at"] = last_seen
        _write_metadata(metadata_path, metadata)
    else:
        last_seen = metadata.get("last_synced_at")

    return {
        "repo": repo,
        "indexed": len(prs),
        "last_synced_at": last_seen,
    }


# Helpers -------------------------------------------------------------------------

def _split_repo(repo: str) -> tuple[str, str]:
    if "/" not in repo:
        raise ValueError("Repository must be in 'owner/name' format")
    owner, name = repo.split("/", 1)
    if not owner or not name:
        raise ValueError("Repository must include both owner and name")
    return owner, name


def _read_metadata(path: Path) -> Dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError:
        return {}


def _write_metadata(path: Path, data: Dict) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True))


def _latest_timestamp(prs) -> Optional[str]:
    timestamps = []
    for pr in prs:
        for key in ("merged_at", "updated_at", "closed_at"):
            value = pr.get(key)
            if value:
                timestamps.append(value)
    if not timestamps:
        return None
    timestamps.sort(key=_timestamp_to_float, reverse=True)
    return timestamps[0]


def _timestamp_to_float(value: str) -> float:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    return datetime.fromisoformat(value).timestamp()


__all__ = ["sync_latest"]
