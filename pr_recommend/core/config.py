"""Configuration utilities for pr_recommend."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from pydantic import BaseModel, Field

load_dotenv()


class Config(BaseModel):
    github_token: Optional[str] = Field(
        default=None,
        description="GitHub personal access token used for authenticated requests.",
    )
    github_api_url: str = Field(
        default="https://api.github.com",
        description="Base URL for the GitHub REST API.",
    )
    embedding_model: str = Field(
        default="sentence-transformers/all-MiniLM-L6-v2",
        description="Sentence transformer model name for embedding generations.",
    )
    base_path: Path = Field(
        default_factory=lambda: Path.home() / ".pr_recommend",
        description="Root path for storing per-repository indices and metadata.",
    )
    request_timeout: float = Field(
        default=30.0,
        description="Timeout in seconds for outbound HTTP requests.",
    )
    fetch_limit: int = Field(
        default=1000,
        description="Default number of pull requests to fetch during sync operations.",
    )
    openai_api_key: Optional[str] = Field(
        default=None,
        description="OpenAI API key used for LLM-based filtering.",
    )
    openai_model: str = Field(
        default="gpt-4o-mini",
        description="OpenAI model name used for LLM-based filtering.",
    )

    class Config:
        arbitrary_types_allowed = True


def get_repo_db_path(owner: str, repo: str) -> Path:
    """Return the base path for a repository, ensuring its existence."""
    config = get_config()
    repo_path = config.base_path / owner / repo
    repo_path.mkdir(parents=True, exist_ok=True)
    return repo_path


@lru_cache(maxsize=1)
def get_config() -> Config:
    """Load configuration from environment variables and defaults."""
    base_path_str = _get_env("PR_RECOMMEND_BASE_PATH")
    base_path = Path(base_path_str) if base_path_str else None

    return Config(
        github_token=_get_env("GITHUB_TOKEN"),
        github_api_url=_get_env("GITHUB_API_URL", "https://api.github.com"),
        embedding_model=_get_env(
            "PR_RECOMMEND_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"
        ),
        base_path=base_path or Path.home() / ".pr_recommend",
        request_timeout=float(_get_env("PR_RECOMMEND_HTTP_TIMEOUT", "30")),
        fetch_limit=int(_get_env("PR_RECOMMEND_FETCH_LIMIT", "1000")),
        openai_api_key=_get_env("OPENAI_API_KEY"),
        openai_model=_get_env("PR_RECOMMEND_OPENAI_MODEL", "gpt-4o-mini"),
    )


def _get_env(key: str, default: Optional[str] = None) -> Optional[str]:
    value = os.getenv(key)
    if value is None:
        return default
    return value


__all__ = ["Config", "get_config", "get_repo_db_path"]
