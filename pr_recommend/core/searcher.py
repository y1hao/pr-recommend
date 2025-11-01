"""Search over indexed pull requests."""
from __future__ import annotations

import re
import yaml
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
    metadatas = results.get("metadatas", [[]])[0]
    documents = results.get("documents", [[]])[0]
    distances = results.get("distances", [[]])[0]

    payload: List[Dict[str, Any]] = []

    if ids:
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

    config = get_config()
    repo_dir = get_repo_db_path(owner, name)
    summary_entries = []
    if config.openai_api_key:
        summaries = _load_summaries(repo_dir)
        if summaries:
            llm_limit = min(limit, len(summaries))
            if llm_limit > 0:
                summary_entries = _select_summary_entries(
                    repo, intent, summaries, llm_limit, include_diff
                )

    seen_urls = {entry["url"] for entry in payload}
    for entry in summary_entries:
        if entry["url"] not in seen_urls:
            payload.append(entry)
            seen_urls.add(entry["url"])

    initial_payload = list(payload)

    filtered = filter_results(
        intent,
        payload,
        include_diff=include_diff,
        progress_callback=progress_callback,
    )

    fallback = initial_payload[:1]

    if not include_diff:
        for entry in filtered:
            entry.pop('details', None)
        for entry in fallback:
            entry.pop('details', None)

    if filtered:
        return filtered
    for entry in fallback:
        entry['llm_fallback'] = True
    return fallback



def _select_summary_entries(
    repo: str,
    intent: str,
    summaries: List[tuple[int, str]],
    limit: int,
    include_diff: bool,
) -> List[Dict[str, Any]]:
    if limit <= 0 or not summaries:
        return []

    summary_map = {number: summary for number, summary in summaries}
    numbers = _rank_summaries(intent, summaries, limit)
    if not numbers:
        numbers = [number for number, _ in summaries[:limit]]

    entries: List[Dict[str, Any]] = []
    for number in numbers:
        summary_text = summary_map.get(number)
        if summary_text is None:
            continue
        url = f"https://github.com/{repo}/pull/{number}"
        try:
            details = fetch_pr_details(url)
        except Exception:
            details = None

        title = (details or {}).get('title') or f"PR #{number}"
        body = (details or {}).get('body') or summary_text
        entry: Dict[str, Any] = {
            'url': (details or {}).get('html_url', url),
            'title': title,
            'number': number,
            'merged_at': (details or {}).get('merged_at'),
            'score': None,
            'document': f"{title}\n\n{body}".strip(),
            'repo': repo,
        }
        if include_diff and details:
            entry['details'] = details
        entries.append(entry)

    return entries


def _load_summaries(repo_dir) -> List[tuple[int, str]]:
    path = repo_dir / 'summaries.yaml'
    if not path.exists():
        return []
    try:
        data = yaml.safe_load(path.read_text()) or []
    except yaml.YAMLError:  # pragma: no cover - corrupt file
        return []

    summaries: List[tuple[int, str]] = []
    if isinstance(data, list):
        for entry in data:
            if not isinstance(entry, dict):
                continue
            number = entry.get('number')
            summary = entry.get('summary')
            if number is None or summary is None:
                continue
            try:
                summaries.append((int(number), str(summary)))
            except (TypeError, ValueError):
                continue
    summaries.sort(key=lambda item: item[0], reverse=True)
    return summaries


def _get_summary_ranker():
    config = get_config()
    api_key = config.openai_api_key
    if not api_key or ChatOpenAI is None:
        return None

    cache = getattr(_get_summary_ranker, '_cache', None)
    if cache and cache.get('key') == api_key and cache.get('model') == config.openai_model:
        return cache['llm']

    llm = ChatOpenAI(model=config.openai_model, temperature=0, api_key=api_key)
    _get_summary_ranker._cache = {'key': api_key, 'model': config.openai_model, 'llm': llm}
    return llm


def _rank_summaries(intent: str, summaries: List[tuple[int, str]], limit: int) -> List[int]:
    ranker = _get_summary_ranker()
    if ranker is None or limit <= 0:
        return []

    prompt_lines = [
        "You are assisting in selecting pull requests relevant to the user's intent.",
        f"Given the list of pull request summaries, return up to {limit} PR numbers that best match the intent.",
        "Respond with the numbers separated by commas or spaces.",
        "",
        f"Intent:\n{intent}",
        "",
        "Pull Request Summaries:",
    ]
    for number, summary in summaries:
        prompt_lines.append(f"PR #{number}: {summary}")
    prompt_lines.append("")
    prompt_lines.append("Top PR numbers:")

    prompt = "\n".join(prompt_lines)

    try:
        if HumanMessage is not None and hasattr(ranker, 'invoke'):
            response = ranker.invoke([HumanMessage(content=prompt)])
        else:
            response = ranker(prompt)
    except Exception:  # pragma: no cover - API errors
        return []

    content = getattr(response, 'content', None)
    if content is None:
        content = str(response)

    candidates = _parse_rank_response(content)
    available = {number for number, _ in summaries}
    ranked: List[int] = []
    for number in candidates:
        if number in available and number not in ranked:
            ranked.append(number)
        if len(ranked) >= limit:
            break
    return ranked


def _parse_rank_response(content: str) -> List[int]:
    numbers = re.findall(r'\d+', content)
    parsed: List[int] = []
    for item in numbers:
        try:
            parsed.append(int(item))
        except ValueError:
            continue
    return parsed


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
