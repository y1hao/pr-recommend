"""LLM-based post filtering for search results."""
from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, List, Optional

from .config import get_config
from .github_client import fetch_pr_details

try:  # pragma: no cover - optional dependency
    from langchain_openai import ChatOpenAI
except ImportError:  # pragma: no cover - optional dependency
    try:
        from langchain.chat_models import ChatOpenAI  # type: ignore
    except ImportError:
        ChatOpenAI = None  # type: ignore

try:  # pragma: no cover - optional dependency
    from langchain_core.messages import HumanMessage
except ImportError:
    try:
        from langchain.schema import HumanMessage  # type: ignore
    except ImportError:
        HumanMessage = None  # type: ignore

_PROMPT_TEMPLATE = (
    "You are a helpful assistant that filters pull requests based on a user's intent.\n"
    "Decide whether the pull request below is relevant to the intent.\n"
    "Respond with a single word: YES if it is relevant, otherwise NO.\n\n"
    "Intent:\n{intent}\n\n"
    "Pull Request Title:\n{title}\n\n"
    "Pull Request Description:\n{body}\n\n"
    "Pull Request Diff Hunks:\n{diff}\n"
)


def filter_results(
    intent: str,
    results: Iterable[Dict[str, Any]],
    include_diff: bool,
    llm: Optional[Any] = None,
    progress_callback: Optional[Callable[[str, Dict[str, Any]], None]] = None,
) -> List[Dict[str, Any]]:
    """Filter search results with an LLM.

    Args:
        intent: Search intent text provided by the caller.
        results: Iterable of search result dictionaries.
        include_diff: Whether diffs were pre-fetched and stored on the results.
        llm: Optional LangChain-compatible LLM instance (primarily for testing).
    """
    results = list(results)
    if not results:
        return []

    config = get_config()
    api_key = config.openai_api_key
    if llm is None:
        if not api_key:
            if progress_callback:
                progress_callback('skip', {'reason': 'missing_api_key'})
            return results
        if ChatOpenAI is None:
            if progress_callback:
                progress_callback('skip', {'reason': 'missing_dependency'})
            return results
        llm = ChatOpenAI(
            model=config.openai_model,
            temperature=0,
            api_key=api_key,
        )

    if progress_callback:
        progress_callback('start', {'total': len(results)})

    filtered: List[Dict[str, Any]] = []

    for idx, item in enumerate(results, start=1):
        if progress_callback:
            progress_callback('item', {'index': idx, 'total': len(results), 'url': item.get('url')})
        details = item.get("details") if include_diff else None
        if details is None:
            try:
                details = fetch_pr_details(item["url"])
            except Exception:  # pragma: no cover - network failures
                details = None

        title = (details or {}).get("title") or item.get("title") or ""
        body = (details or {}).get("body") or item.get("document") or ""
        diff = _collect_diff(details)

        if _is_relevant(llm, intent, title, body, diff):
            filtered.append(item)

    if progress_callback:
        progress_callback('done', {'kept': len(filtered), 'total': len(results)})
    return filtered


def _collect_diff(details: Optional[Dict[str, Any]]) -> str:
    if not details:
        return ""
    files = details.get("files") or []
    patches: List[str] = []
    for file in files:
        patch = file.get("patch")
        if patch:
            patches.append(patch)
    return "\n\n".join(patches)


def _is_relevant(llm: Any, intent: str, title: str, body: str, diff: str) -> bool:
    prompt = _PROMPT_TEMPLATE.format(intent=intent, title=title, body=body, diff=diff)
    try:
        if hasattr(llm, "invoke"):
            response = llm.invoke([HumanMessage(content=prompt)]) if HumanMessage else llm.invoke(prompt)
        else:
            response = llm(prompt)
    except Exception:  # pragma: no cover - network / API errors
        return True

    content = getattr(response, "content", None)
    if content is None:
        content = str(response)
    decision = content.strip().upper()
    if decision.startswith("YES"):
        return True
    if decision.startswith("NO"):
        return False
    return True


__all__ = ["filter_results"]
