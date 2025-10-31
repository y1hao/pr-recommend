import pytest

from pr_recommend.core import indexer


class DummyEmbedder:
    def encode(self, documents, show_progress_bar=False):
        return [[float(idx)] * 3 for idx, _ in enumerate(documents, start=1)]


class DummyCollection:
    def __init__(self):
        self.payload = None

    def upsert(self, **kwargs):
        self.payload = kwargs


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

    assert collection.payload is not None
    assert collection.payload["ids"] == [prs[0]["html_url"]]
    assert collection.payload["metadatas"][0]["title"] == "Add greeting"
    assert collection.payload["documents"][0].startswith("Add greeting")
