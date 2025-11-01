"""Index pull requests into a Chroma vector store."""
from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, Optional, TYPE_CHECKING

try:  # pragma: no cover - dependency guard
    import chromadb  # type: ignore
except ImportError:  # pragma: no cover - dependency guard
    chromadb = None  # type: ignore

try:  # pragma: no cover - dependency guard
    from sentence_transformers import SentenceTransformer  # type: ignore
except ImportError:  # pragma: no cover - dependency guard
    SentenceTransformer = None  # type: ignore

from .config import get_repo_db_path, get_config

try:  # pragma: no cover - optional dependency
    from langchain_openai import ChatOpenAI
except ImportError:  # pragma: no cover - optional dependency
    try:
        from langchain.chat_models import ChatOpenAI  # type: ignore
    except ImportError:
        ChatOpenAI = None  # type: ignore

try:  # pragma: no cover - optional dependency
    from langchain_core.messages import HumanMessage
except ImportError:  # pragma: no cover - optional dependency
    try:
        from langchain.schema import HumanMessage  # type: ignore
    except ImportError:
        HumanMessage = None  # type: ignore

import yaml
from .github_client import fetch_pr_details

if TYPE_CHECKING:  # pragma: no cover - typing only imports
    from chromadb.api.collection import Collection


def index_prs(
    repo: str,
    prs: Iterable[Dict],
    progress_callback: Callable[..., None] | None = None,
) -> None:
    """Index a set of pull requests for ``owner/name``."""
    prs = list(prs)
    if not prs:
        return

    owner, name = _split_repo(repo)
    repo_dir = get_repo_db_path(owner, name)
    collection = _get_collection(owner, name)
    embedder = _get_embedder()
    summarizer = _get_summarizer()
    summaries, summaries_path = _load_summaries(repo_dir)
    summaries_updated = False
    total = len(prs)

    for idx, pr in enumerate(prs, start=1):
        pr_url = pr.get("html_url")
        if not pr_url:
            if progress_callback:
                progress_callback("index", pr=pr, index=idx, total=total)
            continue

        document = _build_document(pr)
        metadata = {
            "repo": repo,
            "number": pr.get("number"),
            "title": pr.get("title"),
            "merged_at": pr.get("merged_at"),
            "user": (pr.get("user") or {}).get("login"),
        }
        embedding = embedder.encode([document], show_progress_bar=False)[0]
        embedding = [float(value) for value in embedding]

        payload = {
            "ids": [pr_url],
            "embeddings": [embedding],
            "metadatas": [metadata],
            "documents": [document],
        }

        if hasattr(collection, "upsert"):
            collection.upsert(**payload)
        else:  # pragma: no cover - compatibility with older chromadb
            existing = set(sum(collection.get(ids=[pr_url])["ids"], []))
            if pr_url not in existing:
                collection.add(**payload)

        pr_number = pr.get("number")
        if summarizer and pr_number:
            summary = _generate_summary(summarizer, pr_url, pr)
            if summary:
                summaries[int(pr_number)] = summary
                summaries_updated = True

        if progress_callback:
            progress_callback("index", pr=pr, index=idx, total=total)

    if summarizer and summaries_updated:
        _write_summaries(summaries_path, summaries)


def _get_summarizer():
    config = get_config()
    api_key = config.openai_api_key
    if not api_key or ChatOpenAI is None:
        return None

    cache = getattr(_get_summarizer, '_cache', None)
    if cache and cache.get('key') == api_key and cache.get('model') == config.openai_model:
        return cache['llm']

    llm = ChatOpenAI(model=config.openai_model, temperature=0, api_key=api_key)
    _get_summarizer._cache = {'key': api_key, 'model': config.openai_model, 'llm': llm}
    return llm


def _generate_summary(summarizer, pr_url: str, pr: Dict) -> Optional[str]:
    try:
        details = fetch_pr_details(pr_url)
    except Exception:  # pragma: no cover - network or auth failures
        details = None

    title = (details or {}).get('title') or pr.get('title') or ''
    body = (details or {}).get('body') or pr.get('body') or ''
    diff = _collect_diff_text(details)

    prompt = (
        'Summarize the following pull request in one concise sentence focusing on the change '
        'it introduces.\n\n'
        f"Title: {title}\n\n"
        f"Body:\n{body}\n\n"
        f"Key diff hunks (truncated):\n{diff}"
    )

    try:
        if HumanMessage is not None and hasattr(summarizer, 'invoke'):
            response = summarizer.invoke([HumanMessage(content=prompt)])
        else:
            response = summarizer(prompt)
    except Exception:  # pragma: no cover - API errors
        return None

    content = getattr(response, 'content', None)
    if content is None:
        content = str(response)
    summary = content.strip()
    if not summary:
        return None
    return summary.split('\n')[0]


def _load_summaries(repo_dir):
    path = repo_dir / 'summaries.yaml'
    if not path.exists():
        return {}, path
    try:
        data = yaml.safe_load(path.read_text()) or []
    except yaml.YAMLError:  # pragma: no cover - corrupt file
        return {}, path

    summaries: Dict[int, str] = {}
    if isinstance(data, list):
        for entry in data:
            if not isinstance(entry, dict):
                continue
            number = entry.get('number')
            summary = entry.get('summary')
            if number is None or summary is None:
                continue
            try:
                summaries[int(number)] = str(summary)
            except (TypeError, ValueError):
                continue
    return summaries, path


def _write_summaries(path, summaries: Dict[int, str]) -> None:
    items = [
        {'number': int(number), 'summary': summary}
        for number, summary in sorted(summaries.items(), key=lambda item: item[0])
    ]
    path.write_text(yaml.safe_dump(items, sort_keys=False, allow_unicode=True))


def _collect_diff_text(details: Optional[Dict[str, Any]]) -> str:
    if not details:
        return ''
    files = details.get('files') or []
    patches: List[str] = []
    for file in files:
        patch = file.get('patch')
        if patch:
            patches.append(str(patch))
    diff_text = '\n\n'.join(patches)
    return diff_text[:4000]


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
