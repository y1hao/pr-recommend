_Status:_ Completed implementation; retained as documentation only.

# ⚙️ Implementation Plan — `pr_recommend`

## Phase 1 — Core Foundations

### 1. `core/config.py`

**Purpose:** Centralize configuration and path helpers.

**Implements:**

* `get_repo_db_path(owner: str, repo: str) -> Path`
* `get_config() -> Config` (loads GitHub token, embedding model, base path)

**Used by:** all core modules.

---

### 2. `core/github_client.py`

**Purpose:** Interface to GitHub REST API.

**Implements:**

* `fetch_closed_prs(repo: str, limit: int = 1000, since: Optional[str] = None) -> list[dict]`
* `fetch_pr_details(url: str) -> dict`

**Dependencies:** `requests`, `core.config`.

**Used by:** `core.indexer`, `core.updater`.

---

## Phase 2 — Core Data and Indexing

### 3. `core/indexer.py`

**Purpose:** Embed PR text and store vectors in a per-repo ChromaDB instance.

**Implements:**

* `index_prs(repo: str, prs: list[dict]) -> None`

**Dependencies:**

* `sentence-transformers` or OpenAI embeddings
* `chromadb`
* `core.config` for repo paths

**Used by:** `core.updater`, CLI sync command.

---

### 4. `core/searcher.py`

**Purpose:** Perform similarity search over indexed PR embeddings.

**Implements:**

* `search_intent(repo: str, intent: str, limit: int = 5, include_diff: bool = False) -> list[dict]`

**Dependencies:**

* `chromadb`, embedding model
* Optionally calls `core.github_client.fetch_pr_details` when `include_diff=True`

**Used by:** CLI search command, MCP search tool.

---

## Phase 3 — Sync and Maintenance

### 5. `core/updater.py`

**Purpose:** Keep local index up-to-date with latest PRs.

**Implements:**

* `sync_latest(repo: str, limit: int = 1000) -> None`

**Responsibilities:**

* Read/write `metadata.json` under repo path
* Compare `merged_at` timestamps
* Fetch new PRs via `github_client`
* Pass them to `indexer`

**Used by:** CLI sync command, MCP update tool.

---

## Phase 4 — Interfaces

### 6. `cli/main.py`

**Purpose:** Human-facing CLI built with Typer.

**Commands:**

* `sync` → calls `core.updater.sync_latest`
* `search` → calls `core.searcher.search_intent`
* `show` → calls `core.github_client.fetch_pr_details`

**Dependencies:** `typer`, core modules.

---

### 7. `mcp/server.py`

**Purpose:** Machine-facing MCP interface (FastMCP).

**Exposes Tools:**

* `search_prs(intent, repo, limit)` → `core.searcher.search_intent`
* `sync_latest_prs(repo)` → `core.updater.sync_latest`
* `fetch_pr_details(url)` → `core.github_client.fetch_pr_details`

**Dependencies:** `fastmcp`, core modules.

---

## Phase 5 — Optional Enhancements

1. **PR Summary Cache**

   * `core/summary.py`: LLM-generated summaries for embedding optimization.
2. **Multiple Embedding Backends**

   * Abstract embedding into `core/embedder.py`.
3. **Reranking & Clustering**

   * Integrate LangChain similarity or sentence-transformers cosine similarity.

---

## Build Order (for AI Agent)

| Step | Module                  | Depends On                     | Description                      |
| ---- | ----------------------- | ------------------------------ | -------------------------------- |
| 1    | `core/config.py`        | —                              | Configuration and path utilities |
| 2    | `core/github_client.py` | config                         | GitHub API access                |
| 3    | `core/indexer.py`       | config                         | Embedding + vector storage       |
| 4    | `core/searcher.py`      | config, indexer                | Semantic search                  |
| 5    | `core/updater.py`       | github_client, indexer, config | Incremental sync                 |
| 6    | `cli/main.py`           | all core modules               | CLI interface                    |
| 7    | `mcp/server.py`         | all core modules               | MCP API layer                    |

---

## Final Output Expectations

After implementing all modules:

* Running the CLI should allow:

  ```bash
  pr-recommend sync --repo owner/repo
  pr-recommend search "intent" --repo owner/repo
  ```
* MCP server should expose the same via:

  * `search_prs`
  * `sync_latest_prs`
  * `fetch_pr_details`

Local data stored under:

```
~/.pr_recommend/<owner>/<repo>/chroma/
```
