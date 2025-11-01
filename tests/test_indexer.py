import pytest

from pr_recommend.core import indexer


class DummyEmbedder:
    def encode(self, documents, show_progress_bar=False):
        return [[float(idx)] * 3 for idx, _ in enumerate(documents, start=1)]


class DummyCollection:
    def __init__(self):
        self.payloads = []

    def upsert(self, **kwargs):
        self.payloads.append(kwargs)


@pytest.fixture(autouse=True)
def clear_cache():
    if hasattr(indexer._get_embedder, "_model"):
        delattr(indexer._get_embedder, "_model")
    yield


def test_index_prs_upserts(monkeypatch):
    collection = DummyCollection()

    monkeypatch.setattr(indexer, "_get_collection", lambda owner, name: collection)
    monkeypatch.setattr(indexer, "_get_embedder", lambda: DummyEmbedder())

    prs = [
        {
            "html_url": "https://github.com/octocat/hello-world/pull/1",
            "title": "Add greeting",
            "body": "Adds a friendly greeting message",
            "number": 1,
            "merged_at": "2023-01-01T00:00:00Z",
            "user": {"login": "octocat"},
        }
    ]

    indexer.index_prs("octocat/hello-world", prs)

    assert collection.payloads
    payload = collection.payloads[0]
    assert payload["ids"] == [prs[0]["html_url"]]
    assert payload["metadatas"][0]["title"] == "Add greeting"
    assert payload["documents"][0].startswith("Add greeting")


def test_index_prs_reports_progress(monkeypatch):
    collection = DummyCollection()

    monkeypatch.setattr(indexer, "_get_collection", lambda owner, name: collection)
    monkeypatch.setattr(indexer, "_get_embedder", lambda: DummyEmbedder())

    prs = [
        {"html_url": f"https://example.com/pull/{idx}", "title": f"PR {idx}", "number": idx}
        for idx in range(1, 4)
    ]

    events = []

    def progress(event, **payload):
        events.append((event, payload.get("index"), payload.get("total")))

    indexer.index_prs("octocat/hello-world", prs, progress_callback=progress)

    assert events
    assert all(event[0] == "index" for event in events)
    assert events[-1][1] == len(prs)
    assert events[-1][2] == len(prs)


def test_index_prs_writes_summaries(monkeypatch, tmp_path):
    repo_dir = tmp_path / 'owner' / 'repo'
    repo_dir.mkdir(parents=True, exist_ok=True)

    collection = DummyCollection()

    monkeypatch.setattr(indexer, "_get_collection", lambda owner, name: collection)
    monkeypatch.setattr(indexer, "_get_embedder", lambda: DummyEmbedder())
    monkeypatch.setattr(indexer, "get_repo_db_path", lambda owner, name: repo_dir)

    class DummySummarizer:
        def __call__(self, prompt):
            class Response:
                content = "Summarized change"
            return Response()

    monkeypatch.setattr(indexer, "_get_summarizer", lambda: DummySummarizer())
    monkeypatch.setattr(indexer, "fetch_pr_details", lambda url: {
        "title": "Add greeting",
        "body": "Adds a friendly greeting message",
        "files": [],
    })

    prs = [
        {
            "html_url": "https://github.com/octocat/hello-world/pull/1",
            "title": "Add greeting",
            "body": "Adds a friendly greeting message",
            "number": 1,
            "merged_at": "2023-01-01T00:00:00Z",
            "user": {"login": "octocat"},
        }
    ]

    indexer.index_prs("owner/repo", prs)

    summary_path = repo_dir / 'summaries.yaml'
    assert summary_path.exists()
    content = summary_path.read_text()
    assert "Summarized change" in content
