_Status:_ Completed implementation; retained as documentation only.

# 🧠 Project Specification — `pr_recommend`

## 1. Overview

`pr_recommend` is a **Python-based local CLI tool and MCP server** that recommends similar pull requests (PRs) based on a given intent or textual description.

It enables:

* Developers to **search historical PRs** for similar tasks or implementations.
* AI coding agents (via MCP) to **retrieve contextual examples** before coding new features.

The system fetches and indexes PRs from GitHub, stores their embeddings locally, and provides semantic search over PR titles and descriptions.

---

## 2. High-Level Architecture

```
            ┌───────────────────────────────┐
            │         CLI Layer             │  ← Typer
            │ (Demo + manual invocation)    │
            └────────────┬──────────────────┘
                         │
                         │
            ┌────────────▼────────────┐
            │         Core Layer      │
            │ (fetch, index, search)  │
            └────────────┬────────────┘
                         │
            ┌────────────▼────────────┐
            │        MCP Server       │  ← FastMCP / LangChain
            │ (Exposes core functions)│
            └────────────┬────────────┘
                         │
          ┌──────────────▼──────────────┐
          │      Vector DB Layer        │  ← Chroma / FAISS / LanceDB
          │ (per-repo local embeddings) │
          └──────────────┬──────────────┘
                         │
          ┌──────────────▼──────────────┐
          │    GitHub API Client Layer  │
          │ (fetch PR metadata & diff)  │
          └─────────────────────────────┘
```

✅ **Dependency direction clarified:**
Both **CLI** and **MCP** depend on the **Core Layer**, which handles the core logic, embedding, and data management.

---

## 3. Project Layout

```
pr_recommend/
├── core/
│   ├── __init__.py
│   ├── github_client.py
│   ├── indexer.py
│   ├── searcher.py
│   ├── updater.py
│   └── config.py
│
├── cli/
│   ├── __init__.py
│   └── main.py
│
├── mcp/
│   ├── __init__.py
│   └── server.py
│
├── scripts/
│   └── pr_recommend.sh
│
├── tests/
│   └── test_indexer.py
│
├── pyproject.toml
├── README.md
└── spec.md  ← this file
```

---

## 4. Environment and Setup

* Python 3.10+
* Virtual environment located in `.venv`

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Set optional environment variables for LLM filtering:

```
OPENAI_API_KEY=sk_your_key
PR_RECOMMEND_OPENAI_MODEL=gpt-4o-mini
```

### Wrapper Script

`scripts/pr_recommend.sh`

```bash
#!/usr/bin/env bash
source .venv/bin/activate
python -m pr_recommend.cli.main "$@"
```

---

## 5. Data Storage Convention

All indexed data is stored under:

```
~/.pr_recommend/
```

Each GitHub repository has its **own subdirectory using owner/repo path syntax**:

```
~/.pr_recommend/
├── octocat/hello-world/
│   ├── chroma/
│   ├── metadata.json
│   └── summaries.yaml
├── company/backend-service/
│   ├── chroma/
│   ├── metadata.json
│   └── summaries.yaml
```

This ensures clean hierarchical organization and natural grouping by GitHub owner.

**Path helper:**

```python
from pathlib import Path

def get_repo_db_path(owner: str, name: str) -> Path:
    base = Path.home() / ".pr_recommend" / owner / name
    base.mkdir(parents=True, exist_ok=True)
    return base
```

---

## 6. Core Modules

| Module             | Purpose                         |
| ------------------ | ------------------------------- |
| `config.py`        | Load tokens, paths, model names |
| `github_client.py` | Fetch PR metadata & diffs       |
| `indexer.py`       | Embed PRs & store vectors       |
| `searcher.py`      | Query embeddings for intent     |
| `updater.py`       | Incremental sync since last run |

**Embedding backend:** `sentence-transformers` or `openai`
**Vector DB:** `Chroma` (local persistent per repo)

---

## 7. CLI Design (`cli/main.py`)

Framework: **Typer**

### Commands

```bash
pr-recommend sync --repo octocat/hello-world
pr-recommend search "add retry logic for S3 uploads" --repo octocat/hello-world
pr-recommend show https://github.com/octocat/hello-world/pull/123
```

### Example Implementation

```python
@app.command()
def search(intent: str, repo: str, limit: int = 5):
    results = core.searcher.search_intent(repo, intent, limit)
    print(format_results(results))
```

---

## 8. MCP Server (`mcp/server.py`)

Framework: **FastMCP**

### Tools exposed

* `search_prs(intent, repo, limit, include_diff=True)`
* `sync_latest_prs(repo)`

Example snippet:

```python
from fastmcp import MCPServer
import core.searcher, core.updater, core.github_client as gh

server = MCPServer("pr_recommend")

@server.tool("search_prs")
def search_prs(intent: str, repo: str, limit: int = 5, include_diff: bool = True):
    return core.searcher.search_intent(repo, intent, limit, include_diff=include_diff)

@server.tool("sync_latest_prs")
def sync_latest_prs(repo: str, limit: int = 1000):
    return core.updater.sync_latest(repo, limit)

if __name__ == "__main__":
    server.run()
```

---

## 9. Vector Database

* One **Chroma instance per repo**
* Path pattern:
  `~/.pr_recommend/<owner>/<repo>/chroma`
* Fields:

| Field       | Type        | Description                |
| ----------- | ----------- | -------------------------- |
| `id`        | str         | PR URL                     |
| `title`     | str         | PR title                   |
| `body`      | str         | PR description             |
| `merged_at` | datetime    | Merge time                 |
| `embedding` | list[float] | 768-d vector               |
| `metadata`  | dict        | Repo name, PR number, etc. |

---

## 10. Data Flow

```
CLI (Typer)          MCP (FastMCP)
     │                    │
     └─────┐        ┌─────┘
           ▼        ▼
           Core Layer
       (GitHub + Embedding)
                │
                ▼
        Local Vector DBs
   ~/.pr_recommend/<owner>/<repo>/
```

---

## 11. Example Usage

```bash
./scripts/pr_recommend.sh sync --repo octocat/hello-world
./scripts/pr_recommend.sh search "add retry logic for S3 uploads" --repo octocat/hello-world
```

Output:

```
Top 3 similar PRs:
1. Add exponential backoff in upload retries (#123)
2. Handle transient S3 errors in client (#98)
3. Improve upload robustness (#45)
```

---

## 12. Implementation Plan (5-Hour Hackathon)

| Step | Component               | Goal                      | Priority |
| ---- | ----------------------- | ------------------------- | -------- |
| 1    | `core/github_client.py` | Fetch closed PRs          | ⭐⭐⭐⭐     |
| 2    | `core/indexer.py`       | Embed + store PRs         | ⭐⭐⭐⭐     |
| 3    | `core/searcher.py`      | Semantic search           | ⭐⭐⭐⭐     |
| 4    | `cli/main.py`           | Typer CLI commands        | ⭐⭐⭐⭐     |
| 5    | `mcp/server.py`         | FastMCP interface         | ⭐⭐⭐      |
| 6    | `updater.py`            | Incremental updates       | ⭐⭐       |
| 7    | Testing & polish        | Basic UX + error handling | ⭐⭐       |

**Stretch goals**

* Add diff fetching enhancements
* Add OpenAI embedding fallback
* LLM-based reranking for better matches

---

## 13. Dependencies

| Category   | Package                             | Purpose                |
| ---------- | ----------------------------------- | ---------------------- |
| CLI        | `typer`, `rich`                     | Command interface      |
| MCP        | `fastmcp`, `langchain`, `langchain-openai` | MCP server integration |
| Core       | `requests`, `PyGithub`              | GitHub API             |
| Embeddings | `sentence-transformers` or `openai` | Vectorization          |
| DB         | `chromadb`                          | Vector database        |
| Config     | `python-dotenv`, `pydantic`         | Config management      |

---

## 14. Deliverables

* Fully functional local CLI: `pr_recommend`
* MCP endpoint exposing `search_prs`, `sync_latest_prs`
* Per-repo vector DBs stored under:
  `~/.pr_recommend/<owner>/<repo>/chroma`
* This `spec.md`
* Demo-ready CLI and MCP usage examples
