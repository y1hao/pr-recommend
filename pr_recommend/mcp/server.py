"""FastMCP server exposing pr_recommend capabilities."""
from __future__ import annotations

from typing import Any, Dict

try:
    from fastmcp import MCPServer
except ImportError as exc:  # pragma: no cover - dependency guard
    raise ImportError("fastmcp is required to run the MCP server") from exc

from pr_recommend.core import get_config
from pr_recommend.core.github_client import fetch_pr_details
from pr_recommend.core.searcher import search_intent
from pr_recommend.core.updater import sync_latest


DEFAULT_FETCH_LIMIT = get_config().fetch_limit

server = MCPServer("pr_recommend")


@server.tool("search_prs")
def search_prs(intent: str, repo: str, limit: int = 5, include_diff: bool = False):
    return search_intent(repo, intent, limit=limit, include_diff=include_diff)


@server.tool("sync_latest_prs")
def sync_latest_prs(repo: str, limit: int = DEFAULT_FETCH_LIMIT):
    return sync_latest(repo, limit=limit)


@server.tool("fetch_pr_details")
def fetch_pr_details_tool(url: str) -> Dict[str, Any]:
    return fetch_pr_details(url)


def main() -> None:
    server.run()


if __name__ == "__main__":
    main()


__all__ = ["server", "main"]
