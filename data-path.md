# Data Path Documentation

This document visualizes the data flow through the pr-recommend system for both indexing and search operations.

## Mermaid Diagrams

### Indexing Data Path (Sync Flow)

```mermaid
flowchart TD
    A[User Input] --> B[CLI/MCP Interface]
    A --> |CLI: pr-recommend sync<br/>MCP: sync_latest| B
    
    B --> C[Core Updater]
    
    C --> D[Read metadata.json<br/>Get last_synced_at<br/>Compute fetch window]
    
    D --> E[GitHub Client]
    E --> |Build API URL<br/>Add auth headers<br/>Paginate requests| F[GitHub REST API]
    
    F --> |GET /repos/owner/repo/pulls<br/>Response| G[PR Data]
    
    G --> H[Core Indexer]
    
    H --> I[Document Builder<br/>Combine title + body]
    H --> J[Sentence Transformers<br/>Embedding Model]
    
    I --> K[Document Text]
    J --> L[Embedding Vector<br/>768-dim]
    
    K --> M[ChromaDB Collection]
    L --> M
    
    M --> |upsert| N[Persistent Storage<br/>~/.pr_recommend/owner/repo/chroma]
    
    H -.->|Optional| O[Summary Generation<br/>If OpenAI API Key]
    O --> |Fetch PR details| P[GitHub Client]
    P --> |Fetch diff chunks| Q[OpenAI GPT]
    Q --> |Generate summary| R[summaries.yaml]
    
    M --> S[Update metadata.json<br/>last_synced_at]
    
    style A fill:#e1f5ff
    style B fill:#fff4e1
    style C fill:#fff4e1
    style D fill:#fff4e1
    style E fill:#fff4e1
    style F fill:#ffebee
    style H fill:#fff4e1
    style M fill:#e8f5e9
    style N fill:#e8f5e9
    style O fill:#f3e5f5,stroke-dasharray: 5 5
    style Q fill:#f3e5f5,stroke-dasharray: 5 5
    style R fill:#f3e5f5,stroke-dasharray: 5 5
```

### Search Data Path

```mermaid
flowchart TD
    A[User Input] --> B[CLI/MCP Interface]
    A --> |CLI: pr-recommend search 'intent'<br/>MCP: search_intent| B
    
    B --> C[Core Searcher]
    
    C --> D[Sentence Transformers<br/>Embedding Model]
    
    D --> |Query Embedding<br/>768-dim vector| E[ChromaDB Query]
    
    E --> |query_embeddings<br/>n_results=5<br/>cosine similarity| F[ChromaDB Collection]
    
    F --> |ids, metadatas<br/>documents, distances| G[Build Initial Results]
    
    G --> |For each PR| H[Result Set]
    
    C -.->|Optional: If OpenAI| I[Summary-Based Ranking]
    I --> J[Load summaries.yaml]
    J --> K[OpenAI GPT<br/>Rank by intent]
    K --> L[Fetch PR details<br/>if needed]
    L --> M[Merge with Results]
    
    H --> N[LLM Filter<br/>Optional]
    M --> N
    
    N --> |For each result| O[Fetch PR details<br/>if not cached]
    O --> P[Extract title, body, diff]
    P --> Q[Build relevance prompt]
    Q --> R[OpenAI GPT]
    R --> |YES/NO response| S[Filter Results]
    
    S --> T[Post-Processing]
    T --> |Fallback if empty<br/>Add diff if requested<br/>Sort by relevance| U[Return Results]
    
    H -.->|If LLM filter empty| V[Fallback Top Result]
    V --> U
    
    style A fill:#e1f5ff
    style B fill:#fff4e1
    style C fill:#fff4e1
    style D fill:#fff4e1
    style E fill:#fff4e1
    style F fill:#e8f5e9
    style I fill:#f3e5f5,stroke-dasharray: 5 5
    style K fill:#f3e5f5,stroke-dasharray: 5 5
    style N fill:#f3e5f5,stroke-dasharray: 5 5
    style R fill:#f3e5f5,stroke-dasharray: 5 5
    style U fill:#c8e6c9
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

