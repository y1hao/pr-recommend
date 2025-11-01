# Data Path Documentation

This document visualizes the data flow through the pr-recommend system for both indexing and search operations.

## Indexing Data Path (Sync Flow)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              USER INPUT                                     │
│                     CLI: pr-recommend sync --repo owner/repo                │
│                     MCP: sync_latest(repo="owner/repo")                     │
└──────────────────────────────┬──────────────────────────────────────────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │   CLI/MCP Interface  │
                    │   (main.py/server.py)│
                    └──────────┬───────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │    Core Updater      │
                    │   (updater.py)       │
                    └──────────┬───────────┘
                               │
                               ▼
                    ┌──────────────────────────────────────────┐
                    │  Read: metadata.json                    │
                    │  ────────────────────                    │
                    │  Get last_synced_at timestamp           │
                    │  Compute fetch window                   │
                    └──────────┬───────────────────────────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │   GitHub Client      │
                    │  (github_client.py)  │
                    │  ─────────────────── │
                    │  1. Build API URL    │
                    │  2. Add auth headers │
                    │  3. Paginate requests│
                    │  4. Filter by time   │
                    └──────────┬───────────┘
                               │
                               ▼
                    ┌────────────────────────────────────────┐
                    │         GitHub REST API                │
                    │  GET /repos/{owner}/{repo}/pulls       │
                    │  Response: List[PR_JSON]               │
                    └──────────┬─────────────────────────────┘
                               │
                               ▼
                    ┌──────────────────────────────────────────────┐
                    │  PR Data Structure:                         │
                    │  {                                          │
                    │    "number": 123,                           │
                    │    "title": "Fix bug",                      │
                    │    "body": "Description...",                │
                    │    "merged_at": "2024-01-01T00:00:00Z",     │
                    │    "html_url": "https://github.com/...",    │
                    │    "user": {"login": "author"}              │
                    │  }                                          │
                    └──────────┬──────────────────────────────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │    Core Indexer      │
                    │   (indexer.py)       │
                    └──────────┬───────────┘
                               │
                ┌──────────────┴──────────────┐
                │                             │
                ▼                             ▼
    ┌──────────────────────┐     ┌──────────────────────┐
    │   Document Builder   │     │   Sentence          │
    │                      │     │   Transformers      │
    │ Combine title + body │     │   (Embedding Model) │
    │                      │     └──────────┬───────────┘
    └──────────┬───────────┘                │
               │                             │
               ▼                             ▼
    ┌──────────────────────┐     ┌─────────────────────────────┐
    │  document:           │     │  embedding:                 │
    │  "Fix bug            │     │  [0.123, -0.456, ...]       │
    │                      │     │  (768-dim vector)           │
    │  Description..."     │     └─────────────────────────────┘
    └──────────┬───────────┘
               │
               │ (for each PR)
               ▼
    ┌──────────────────────────────────────────────┐
    │  ChromaDB Collection:                        │
    │  ─────────────────────                        │
    │  upsert(                                      │
    │    ids=[pr_url],                             │
    │    embeddings=[embedding_vector],            │
    │    documents=[document_text],                │
    │    metadatas={                               │
    │      "repo": "owner/repo",                   │
    │      "number": 123,                          │
    │      "title": "Fix bug",                     │
    │      "merged_at": "2024-01-01T00:00:00Z",    │
    │      "user": "author"                        │
    │    }                                         │
    │  )                                            │
    └──────────┬───────────────────────────────────┘
               │
               ▼
    ┌──────────────────────────────────────────────┐
    │  Persistent Storage:                         │
    │  ~/.pr_recommend/owner/repo/chroma/          │
    │  ─────────────────────                       │
    │  • Collection "prs" (cosine distance)        │
    │  • Vectors stored on disk                    │
    │  • Metadata indexed for fast lookups         │
    └──────────┬───────────────────────────────────┘
               │
               ▼
    ┌──────────────────────────────────────────────┐
    │  Optional: Summary Generation (if OpenAI)    │
    │  ─────────────────────                       │
    │  1. Fetch PR details (title, body, diff)     │
    │  2. Build prompt with diff chunks            │
    │  3. Call OpenAI GPT for summary              │
    │  4. Store in summaries.yaml                  │
    └──────────┬───────────────────────────────────┘
               │
               ▼
    ┌──────────────────────────────────────────────┐
    │  Update metadata.json:                       │
    │  {                                           │
    │    "last_synced_at": "2024-01-01T00:00:00Z"  │
    │  }                                           │
    └──────────────────────────────────────────────┘
```

## Search Data Path

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              USER INPUT                                     │
│          CLI: pr-recommend search "fix authentication bug" --repo owner/repo│
│          MCP: search_intent(repo="owner/repo", intent="...")                │
└──────────────────────────────┬──────────────────────────────────────────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │   CLI/MCP Interface  │
                    │   (main.py/server.py)│
                    └──────────┬───────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │    Core Searcher     │
                    │   (searcher.py)      │
                    └──────────┬───────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │   Sentence           │
                    │   Transformers       │
                    │   (Embedding Model)  │
                    └──────────┬───────────┘
                               │
                               ▼
                    ┌──────────────────────────────────────────────┐
                    │  query_embedding:                           │
                    │  [0.789, 0.123, -0.456, ...]                │
                    │  (768-dim vector)                           │
                    └──────────┬───────────────────────────────────┘
                               │
                               ▼
                    ┌──────────────────────────────────────────────┐
                    │  ChromaDB Query:                            │
                    │  ─────────────────                           │
                    │  collection.query(                          │
                    │    query_embeddings=[query_embedding],      │
                    │    n_results=5                              │
                    │  )                                           │
                    │                                              │
                    │  Returns (using cosine similarity):         │
                    │  - ids: PR URLs                             │
                    │  - metadatas: PR metadata                   │
                    │  - documents: PR text                       │
                    │  - distances: similarity scores             │
                    └──────────┬───────────────────────────────────┘
                               │
                               ▼
                    ┌──────────────────────────────────────────────┐
                    │  Build Initial Results:                     │
                    │  ────────────────────                        │
                    │  For each PR:                               │
                    │  {                                          │
                    │    "url": "https://github.com/.../pull/123",│
                    │    "title": "Fix bug",                      │
                    │    "number": 123,                           │
                    │    "score": 0.85,                           │
                    │    "document": "Fix bug\n\n...",            │
                    │    "repo": "owner/repo"                     │
                    │  }                                          │
                    └──────────┬───────────────────────────────────┘
                               │
                               ▼
                    ┌──────────────────────────────────────────────┐
                    │  Optional: Summary-Based Ranking (if OpenAI)│
                    │  ─────────────────────                       │
                    │  1. Load summaries.yaml                     │
                    │  2. Rank summaries by intent                │
                    │  3. Merge with vector results               │
                    │  4. Fetch additional PR details if needed   │
                    └──────────┬───────────────────────────────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │    LLM Filter        │
                    │   (filtering.py)     │
                    │   ─────────────────  │
                    │   (Optional)         │
                    └──────────┬───────────┘
                               │
                               ▼
                    ┌──────────────────────────────────────────────┐
                    │  For each result:                           │
                    │  ─────────────────                           │
                    │  1. Fetch PR details (if not cached)        │
                    │  2. Extract title, body, diff               │
                    │  3. Build relevance prompt                  │
                    │  4. Call OpenAI GPT                         │
                    │  5. Parse YES/NO response                   │
                    │  6. Keep relevant results                   │
                    └──────────┬───────────────────────────────────┘
                               │
                               ▼
                    ┌──────────────────────────────────────────────┐
                    │  Post-Processing:                           │
                    │  ─────────────────                           │
                    │  • Fallback to top result if all filtered   │
                    │  • Add detailed diff if requested           │
                    │  • Sort by relevance                        │
                    └──────────┬───────────────────────────────────┘
                               │
                               ▼
                    ┌──────────────────────────────────────────────┐
                    │  Return to User:                            │
                    │  List[PR_Match]                              │
                    └──────────────────────────────────────────────┘
```

## Data Structures

### PR Metadata (from GitHub API)
```python
{
    "number": int,              # PR number
    "title": str,               # PR title
    "body": str,                # PR description
    "html_url": str,            # Full URL to PR
    "merged_at": str,           # ISO 8601 timestamp
    "updated_at": str,          # ISO 8601 timestamp
    "closed_at": str,           # ISO 8601 timestamp
    "user": {
        "login": str            # Author username
    }
}
```

### PR Details (with diff)
```python
{
    # ... all metadata fields ...
    "files": [
        {
            "filename": str,    # Path to file
            "status": str,      # "added", "modified", "removed"
            "changes": int,     # Total line changes
            "patch": str        # Unified diff content
        }
    ]
}
```

### Indexed PR (in ChromaDB)
```python
{
    "id": str,                  # PR URL (unique identifier)
    "embedding": List[float],   # 768-dim vector
    "document": str,            # Combined title + body
    "metadata": {
        "repo": str,            # "owner/repo"
        "number": int,
        "title": str,
        "merged_at": str,
        "user": str
    }
}
```

### Search Result
```python
{
    "url": str,                 # PR URL
    "title": str,               # PR title
    "number": int,              # PR number
    "merged_at": str,           # Timestamp
    "score": float,             # Similarity score (0-1)
    "document": str,            # Full text
    "repo": str,                # "owner/repo"
    "details": Dict,            # Optional: full PR details with diff
    "llm_fallback": bool        # True if returned due to empty filter
}
```

## Key Components Summary

| Component | Purpose | Input | Output |
|-----------|---------|-------|--------|
| **github_client** | Fetch PR data | `owner/repo`, timestamp | `List[PR_JSON]` |
| **indexer** | Embed & store PRs | `List[PR_JSON]` | ChromaDB upserts |
| **searcher** | Find similar PRs | `intent: str` | `List[PR_Match]` |
| **filtering** | LLM relevance check | `List[PR_Match]`, `intent` | `List[PR_Match]` |
| **updater** | Orchestrate sync | `owner/repo` | Index + metadata update |

## Storage Layout

```
~/.pr_recommend/
└── owner/
    └── repo/
        ├── metadata.json          # Last sync timestamp
        ├── summaries.yaml         # LLM-generated summaries (optional)
        └── chroma/                # ChromaDB persistent storage
            └── (database files)
```

## Data Flow Characteristics

1. **Indexing (Sync)**
   - Pulls data from GitHub REST API
   - Transforms PRs into embeddings using sentence-transformers
   - Stores in ChromaDB with cosine similarity index
   - Optional: generates summaries via OpenAI
   - Updates metadata for incremental syncs

2. **Searching**
   - Converts natural language intent to embedding
   - Queries ChromaDB for similar vectors
   - Optional: re-ranks using LLM-generated summaries
   - Optional: filters results with LLM relevance check
   - Returns ranked list of PR matches

3. **LLM Integration Points**
   - Summary generation during indexing (optional)
   - Summary-based ranking during search (optional)
   - Post-search relevance filtering (optional)
   - All require OpenAI API key; graceful degradation if missing

