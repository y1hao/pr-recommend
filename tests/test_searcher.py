import types

import pytest

from pr_recommend.core import searcher


class DummyCollection:
    def __init__(self, result):
        self._result = result

    def query(self, query_embeddings, n_results):
        return self._result


class DummyEmbedder:
    def encode(self, texts, show_progress_bar=False):
        return [[0.0] * 3 for _ in texts]


@pytest.fixture(autouse=True)
def reset_caches():
    if hasattr(searcher, '_get_summary_ranker') and hasattr(searcher._get_summary_ranker, '_cache'):
        delattr(searcher._get_summary_ranker, '_cache')
    yield


def test_search_intent_includes_summary_entries(monkeypatch, tmp_path):
    repo_dir = tmp_path / 'owner' / 'repo'
    repo_dir.mkdir(parents=True, exist_ok=True)
    (repo_dir / 'summaries.yaml').write_text(
        "- number: 2\n  summary: Fix login bug\n"
    )

    class DummyConfig:
        openai_api_key = 'key'
        openai_model = 'gpt-4o-mini'

    monkeypatch.setattr(searcher, 'get_config', lambda: DummyConfig())
    monkeypatch.setattr(searcher, 'get_repo_db_path', lambda owner, name: repo_dir)
    monkeypatch.setattr(searcher, '_maybe_get_collection', lambda owner, name: DummyCollection({
        'ids': [["https://github.com/owner/repo/pull/1"]],
        'metadatas': [[{'title': 'Add feature', 'number': 1, 'merged_at': None, 'repo': 'owner/repo'}]],
        'documents': [["Add feature body"]],
        'distances': [[0.1]],
    }))
    monkeypatch.setattr(searcher, '_get_embedder', lambda: DummyEmbedder())
    monkeypatch.setattr(searcher, '_rank_summaries', lambda intent, summaries, limit: [2])
    monkeypatch.setattr(searcher, 'fetch_pr_details', lambda url: {
        'title': 'Fix login bug',
        'body': 'Fixes login issue',
        'merged_at': None,
        'files': [],
        'html_url': url,
    })
    monkeypatch.setattr(searcher, 'filter_results', lambda intent, payload, include_diff, progress_callback: payload)

    results = searcher.search_intent('owner/repo', 'fix login bug', limit=3, include_diff=False)
    urls = {item['url'] for item in results}
    assert 'https://github.com/owner/repo/pull/1' in urls
    assert 'https://github.com/owner/repo/pull/2' in urls


def test_search_intent_returns_fallback_when_filtered(monkeypatch, tmp_path):
    repo_dir = tmp_path / 'owner' / 'repo'
    repo_dir.mkdir(parents=True, exist_ok=True)

    class DummyConfig:
        openai_api_key = 'key'
        openai_model = 'gpt-4o-mini'

    monkeypatch.setattr(searcher, 'get_config', lambda: DummyConfig())
    monkeypatch.setattr(searcher, 'get_repo_db_path', lambda owner, name: repo_dir)
    monkeypatch.setattr(searcher, '_maybe_get_collection', lambda owner, name: DummyCollection({
        'ids': [["https://github.com/owner/repo/pull/1"]],
        'metadatas': [[{'title': 'Add feature', 'number': 1, 'merged_at': None, 'repo': 'owner/repo'}]],
        'documents': [["Add feature body"]],
        'distances': [[0.1]],
    }))
    monkeypatch.setattr(searcher, '_get_embedder', lambda: DummyEmbedder())
    monkeypatch.setattr(searcher, 'filter_results', lambda intent, payload, include_diff, progress_callback: [])

    results = searcher.search_intent('owner/repo', 'something', limit=3, include_diff=False)
    assert len(results) == 1
    assert results[0].get('llm_fallback') is True
