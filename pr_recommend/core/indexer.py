"""Index pull requests into a Chroma vector store."""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, TYPE_CHECKING

try:  # pragma: no cover - dependency guard
    import chromadb  # type: ignore
except ImportError:  # pragma: no cover - dependency guard
    chromadb = None  # type: ignore

try:  # pragma: no cover - dependency guard
    from sentence_transformers import SentenceTransformer  # type: ignore
except ImportError:  # pragma: no cover - dependency guard
    SentenceTransformer = None  # type: ignore

from .config import get_repo_db_path, get_config

if TYPE_CHECKING:  # pragma: no cover - typing only imports
    from chromadb.api.collection import Collection


def index_prs(repo: str, prs: Iterable[Dict]) -> None:
    """Index a set of pull requests for ``owner/name``."""
    prs = list(prs)
    if not prs:
        return

    owner, name = _split_repo(repo)
    collection = _get_collection(owner, name)
    embedder = _get_embedder()

    documents: List[str] = []
    metadatas: List[Dict[str, Any]] = []
    ids: List[str] = []

    for pr in prs:
        pr_url = pr.get("html_url")
        if not pr_url:
            continue
        documents.append(_build_document(pr))
        metadatas.append(
            {
                "repo": repo,
                "number": pr.get("number"),
                "title": pr.get("title"),
                "merged_at": pr.get("merged_at"),
                "user": (pr.get("user") or {}).get("login"),
            }
        )
        ids.append(pr_url)

    if not ids:
        return

    embeddings = embedder.encode(documents, show_progress_bar=False)
    embeddings = [list(map(float, emb)) for emb in embeddings]

    payload = {
        "ids": ids,
        "embeddings": embeddings,
        "metadatas": metadatas,
        "documents": documents,
    }

    if hasattr(collection, "upsert"):
        collection.upsert(**payload)
    else:  # pragma: no cover - compatibility with older chromadb
        existing = set(sum(collection.get(ids=ids)["ids"], []))
        new_indices = [idx for idx, pr_id in enumerate(ids) if pr_id not in existing]
        if new_indices:
            collection.add(
                ids=[ids[i] for i in new_indices],
                embeddings=[embeddings[i] for i in new_indices],
                metadatas=[metadatas[i] for i in new_indices],
                documents=[documents[i] for i in new_indices],
            )


# Helpers -------------------------------------------------------------------------

def _get_collection(owner: str, name: str):
    if chromadb is None:  # pragma: no cover - defensive guard
        raise ImportError("chromadb is required for indexing")

    repo_dir = get_repo_db_path(owner, name)
    chroma_path = repo_dir / "chroma"
    chroma_path.mkdir(parents=True, exist_ok=True)

    client = chromadb.PersistentClient(path=str(chroma_path))
    return client.get_or_create_collection(name="prs", metadata={"hnsw:space": "cosine"})


def _get_embedder():
    if SentenceTransformer is None:  # pragma: no cover - defensive guard
        raise ImportError("sentence-transformers is required for embedding")

    config = get_config()
    if not hasattr(_get_embedder, "_model"):
        _get_embedder._model = SentenceTransformer(config.embedding_model)  # type: ignore[attr-defined]
    return _get_embedder._model  # type: ignore[attr-defined]


def _split_repo(repo: str) -> tuple[str, str]:
    if "/" not in repo:
        raise ValueError("Repository must be in 'owner/name' format")
    owner, name = repo.split("/", 1)
    if not owner or not name:
        raise ValueError("Repository must include both owner and name")
    return owner, name


def _build_document(pr: Dict) -> str:
    title = pr.get("title") or ""
    body = pr.get("body") or ""
    return f"{title}\n\n{body}".strip()


__all__ = ["index_prs"]
