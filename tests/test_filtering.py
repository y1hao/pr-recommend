from pr_recommend.core import filtering


class YesLLM:
    def __init__(self):
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)

        class Response:
            content = "YES"

        return Response()


class NoLLM(YesLLM):
    def invoke(self, messages):
        self.calls.append(messages)

        class Response:
            content = "NO"

        return Response()


def test_filter_results_without_api_key(monkeypatch):
    # Ensure we fall back to returning all results when no API key is configured.
    class DummyConfig:
        openai_api_key = None
        openai_model = "gpt-4o-mini"

    monkeypatch.setattr(filtering, "get_config", lambda: DummyConfig())

    results = [
        {"url": "https://example.com/1", "title": "Add login", "document": "Adds login"},
        {"url": "https://example.com/2", "title": "Fix bug", "document": "Fix"},
    ]

    filtered = filtering.filter_results("intent", results, include_diff=False)
    assert filtered == results


def test_filter_results_with_llm_filters(monkeypatch):
    class DummyConfig:
        openai_api_key = "test"
        openai_model = "gpt-4o-mini"

    monkeypatch.setattr(filtering, "get_config", lambda: DummyConfig())
    monkeypatch.setattr(filtering, "fetch_pr_details", lambda url: {"title": "Login", "body": "Add login", "files": []})

    llm = NoLLM()
    results = [
        {"url": "https://example.com/1", "title": "Add login", "document": "Adds login"},
    ]

    filtered = filtering.filter_results("intent", results, include_diff=False, llm=llm)
    assert filtered == []

    yes_llm = YesLLM()
    filtered_yes = filtering.filter_results("intent", results, include_diff=False, llm=yes_llm)
    assert filtered_yes == results


def test_filter_results_progress_callback(monkeypatch):
    class DummyConfig:
        openai_api_key = 'test'
        openai_model = 'gpt-4o-mini'

    monkeypatch.setattr(filtering, 'get_config', lambda: DummyConfig())
    monkeypatch.setattr(filtering, 'fetch_pr_details', lambda url: {'title': 'Login', 'body': 'Add login', 'files': []})

    events = []

    def progress(event, payload):
        events.append((event, payload))

    filtering.filter_results(
        'intent',
        [{'url': 'https://example.com/1', 'title': 'Add login', 'document': 'Adds login'}],
        include_diff=False,
        llm=YesLLM(),
        progress_callback=progress,
    )

    assert events[0][0] == 'start'
    assert any(event == 'item' for event, _ in events)
    assert any(event == 'done' for event, _ in events)
