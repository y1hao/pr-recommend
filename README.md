# pr-recommend

> This is a hackathon project I did at Watchful on 1st Nov, 2025.

`pr-recommend` is a local-first developer assistant that surfaces historical pull requests matching a textual intent. It offers both a Typer CLI and an MCP server interface, making it useful for humans and AI coding agents alike.

## Features

- Fetch and index merged pull requests from GitHub.
- Embed PR titles and descriptions with sentence-transformers.
- Persist embeddings locally with ChromaDB, organized per repository.
- Maintain a YAML summary log of indexed pull requests for quick browsing.
- Run semantic searches for similar work using natural language queries.
- Optionally post-filter results with an OpenAI LLM for tighter relevance.
- Expose the same capabilities via a FastMCP server for automation.

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
```

Set required environment variables in a `.env` file or your shell:

```dotenv
GITHUB_TOKEN=ghp_your_token
PR_RECOMMEND_EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
PR_RECOMMEND_FETCH_LIMIT=1000
OPENAI_API_KEY=sk_your_key
PR_RECOMMEND_OPENAI_MODEL=gpt-4o-mini
```

## Usage

```bash
./scripts/pr_recommend.sh sync --repo owner/repo
./scripts/pr_recommend.sh sync --repo owner/repo --force-sync
./scripts/pr_recommend.sh search "add retry logic" --repo owner/repo
./scripts/pr_recommend.sh search "add retry logic" --repo owner/repo --full
```

### Running the MCP Server

```bash
source .venv/bin/activate
pr-recommend-mcp
```

The server exposes three tools:

- `search_prs(intent, repo, limit=5, include_diff=True)`
- `sync_latest_prs(repo, limit=1000)`

## Data Storage

All embeddings and metadata are stored under `~/.pr_recommend/<owner>/<repo>/`.

## Development

```bash
pytest
```

See `spec.md`, `plan.md`, and `data-path.md` for architecture and implementation guidance.
