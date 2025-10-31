from pr_recommend.core import updater


def test_sync_latest_emits_fetch_events(monkeypatch, tmp_path):
    repo_dir = tmp_path / "owner" / "repo"
    repo_dir.mkdir(parents=True, exist_ok=True)

    def fake_get_repo_db_path(owner, name):
        assert owner == "owner"
        assert name == "repo"
        return repo_dir

    monkeypatch.setattr(updater, "get_repo_db_path", fake_get_repo_db_path)

    prs = [
        {
            "html_url": "https://example.com/pull/1",
            "title": "Add thing",
            "number": 1,
            "merged_at": "2024-01-01T00:00:00Z",
            "user": {"login": "alice"},
        }
    ]

    monkeypatch.setattr(updater, "fetch_closed_prs", lambda repo, limit, since: prs)

    def fake_index_prs(repo, pr_list, progress_callback=None):
        assert repo == "owner/repo"
        assert pr_list == prs
        if progress_callback:
            progress_callback("index", pr=prs[0], index=1, total=len(pr_list))

    monkeypatch.setattr(updater, "index_prs", fake_index_prs)

    events = []

    def progress(event, **payload):
        events.append((event, payload))

    summary = updater.sync_latest(
        "owner/repo",
        limit=10,
        progress_callback=progress,
        force=True,
    )

    assert summary["indexed"] == 1
    assert [event for event, _ in events[:3]] == ["fetch_start", "fetch_complete", "start"]
    assert events[3][0] == "index"
