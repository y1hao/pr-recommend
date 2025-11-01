"""Core functionality for pr_recommend."""
from .config import Config, get_config, get_repo_db_path
from .github_client import fetch_closed_prs, fetch_pr_details, GitHubAPIError
from .indexer import index_prs
from .searcher import search_intent
from .filtering import filter_results
from .updater import sync_latest

__all__ = [
    "Config",
    "get_config",
    "get_repo_db_path",
    "fetch_closed_prs",
    "fetch_pr_details",
    "GitHubAPIError",
    "index_prs",
    "search_intent",
    "filter_results",
    "sync_latest",
]
