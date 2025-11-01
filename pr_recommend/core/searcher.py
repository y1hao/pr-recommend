"""Search over indexed pull requests."""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, TYPE_CHECKING

try:  # pragma: no cover - dependency guard
    import chromadb  # type: ignore
except ImportError:  # pragma: no cover - dependency guard
    chromadb = None  # type: ignore

try:  # pragma: no cover - dependency guard
    from sentence_transformers import SentenceTransformer  # type: ignore
except ImportError:  # pragma: no cover - dependency guard
    SentenceTransformer = None  # type: ignore

from .config import get_repo_db_path, get_config
from .github_client import fetch_pr_details
from .filtering import filter_results

if TYPE_CHECKING:  # pragma: no cover
    from chromadb.api.collection import Collection


def search_intent(
    repo: str,
    intent: str,
    limit: int = 5,
    include_diff: bool = False,
    progress_callback: Optional[Callable[[str, Dict[str, Any]], None]] = None,
) -> List[Dict[str, Any]]:
    """Search for pull requests similar to the intent string."""
    owner, name = _split_repo(repo)
    collection = _maybe_get_collection(owner, name)
    if collection is None:
        return []

    embedder = _get_embedder()
    query_embedding = embedder.encode([intent])[0].tolist()

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=limit,
    )

    ids = results.get("ids", [[]])[0]
    if not ids:
        return []

    metadatas = results.get("metadatas", [[]])[0]
    documents = results.get("documents", [[]])[0]
    distances = results.get("distances", [[]])[0]

    payload: List[Dict[str, Any]] = []

    for idx, pr_id in enumerate(ids):
        meta = metadatas[idx] if idx < len(metadatas) else {}
        doc = documents[idx] if idx < len(documents) else None
        distance = distances[idx] if idx < len(distances) else None
        similarity: Optional[float]
        if distance is not None:
            similarity = 1 - distance
        else:
            similarity = None

        entry: Dict[str, Any] = {
            "url": pr_id,
            "title": meta.get("title"),
            "number": meta.get("number"),
            "merged_at": meta.get("merged_at"),
            "score": similarity,
            "document": doc,
            "repo": meta.get("repo", repo),
        }

        if include_diff:
            entry["details"] = fetch_pr_details(pr_id)

        payload.append(entry)

    filtered = filter_results(
        intent,
        payload,
        include_diff=include_diff,
        progress_callback=progress_callback,
    )

    fallback = payload[:1]

    if not include_diff:
        for entry in filtered:
            entry.pop('details', None)
        for entry in fallback:
            entry.pop('details', None)

    if filtered:
        return filtered
    return fallback


# Helpers -------------------------------------------------------------------------

def _maybe_get_collection(owner: str, name: str):
    if chromadb is None:  # pragma: no cover - defensive guard
        raise ImportError("chromadb is required for searching")

    repo_dir = get_repo_db_path(owner, name)
    chroma_path = repo_dir / "chroma"
    if not chroma_path.exists():
        return None

    client = chromadb.PersistentClient(path=str(chroma_path))
    collections = {col.name: col for col in client.list_collections()}
    return collections.get("prs")


def _split_repo(repo: str) -> tuple[str, str]:
    if "/" not in repo:
        raise ValueError("Repository must be in 'owner/name' format")
    owner, name = repo.split("/", 1)
    if not owner or not name:
        raise ValueError("Repository must include both owner and name")
    return owner, name


def _get_embedder():
    if SentenceTransformer is None:  # pragma: no cover - defensive guard
        raise ImportError("sentence-transformers is required for searching")

    config = get_config()
    if not hasattr(_get_embedder, "_model"):
        _get_embedder._model = SentenceTransformer(config.embedding_model)  # type: ignore[attr-defined]
    return _get_embedder._model  # type: ignore[attr-defined]


__all__ = ["search_intent"]
