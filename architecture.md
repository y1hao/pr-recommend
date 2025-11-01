# pr-recommend Architecture Guide

## 1. Repository Layout

```
pr_recommend/
├── cli/
│   ├── __init__.py
│   └── main.py          # Typer CLI entry point and UX helpers
├── core/
│   ├── __init__.py
│   ├── config.py        # Configuration, path helpers, env overrides
│   ├── github_client.py # GitHub API calls for PRs and metadata
│   ├── indexer.py       # Embedding + Chroma persistence
│   ├── searcher.py      # Vector search over PR embeddings
│   └── updater.py       # Sync orchestration (fetch + index)
├── mcp/
│   ├── __init__.py
│   └── server.py        # FastMCP server exposing core functionality
├── scripts/
│   └── pr_recommend.sh  # Convenience launcher for the CLI
├── tests/
│   ├── test_indexer.py  # Indexer unit tests + progress hooks
│   └── test_updater.py  # Sync progress lifecycle tests
├── ARCHITECTURE.md
├── README.md
├── plan.md
├── pyproject.toml
└── spec.md
```

## 2. High-Level Architecture

```
                ┌───────────────────────────┐
                │           CLI             │
                │        (Typer/Rich)       │
                └────────────┬──────────────┘
                             │
                ┌────────────▼──────────────┐
                │          Core             │
                │  config · github · index  │
                │  search · updater         │
                └────────────┬──────────────┘
                             │
                ┌────────────▼──────────────┐
                │         MCP Server        │
                │      (FastMCP tools)      │
                └────────────┬──────────────┘
                             │
                ┌────────────▼──────────────┐
                │       Vector Store        │
                │   (Chroma per repository) │
                └────────────┬──────────────┘
                             │
                ┌────────────▼──────────────┐
                │       GitHub API          │
                │ (PR metadata / file diffs)│
                └───────────────────────────┘
```

- **CLI** and **MCP** are thin shells that fan out to the **core** package.
- The **core** package centralises configuration, update orchestration, vector indexing, and semantic search.
- Persistent embeddings live in Chroma directories under `~/.pr_recommend/<owner>/<repo>/`.

## 3. Data Flow

1. **Sync** (`sync_latest`)
   - CLI or MCP calls the core updater.
   - Updater reads `metadata.json` for the repo, decides the fetch window, and emits progress events.
   - GitHub client retrieves closed PR data, indexer embeds each PR and writes to Chroma, and metadata is updated.

2. **Search** (`search_intent`)
   - Caller queries the core searcher with a free-form intent string.
   - Searcher generates an embedding with `sentence-transformers`, queries the Chroma collection, and returns ranked PR matches (optionally hydrated with GitHub details).
   - Results pass through an optional OpenAI-powered filter that removes irrelevant matches when an API key is configured.

3. **Show** (`fetch_pr_details`)
   - Fetches PR metadata and file list directly from GitHub for human-readable inspection or CLI detail rendering.

## 4. Key Directories and Files

- `~/.pr_recommend/<owner>/<repo>/metadata.json` — last sync timestamp and additional repo metadata.
- `~/.pr_recommend/<owner>/<repo>/summaries.yaml` — concise LLM-generated summaries for quick browsing.
- `~/.pr_recommend/<owner>/<repo>/chroma/` — persistent Chroma database storing PR embeddings.

## 5. Extensibility Notes

- Additional progress events can be consumed by both CLI and MCP clients thanks to the shared callback surface in `core.updater` and `core.indexer`.
- Alternative embedding backends or vector stores can be introduced by swapping implementations in `core.indexer`/`core.searcher` while retaining the same public API consumed by interfaces.
- The MCP layer simply reuses core functions, so new capabilities should be exposed through core first, then registered as CLI commands or MCP tools.
