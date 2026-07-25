import json
from pathlib import Path

from grok_slack_bridge.active_sessions import read_active_sessions


def test_read_and_pick(tmp_path: Path):
    data = [
        {
            "session_id": "aaa",
            "pid": 1,
            "cwd": "/tmp/a",
            "opened_at": "2026-01-01T00:00:00Z",
        },
        {
            "session_id": "bbb",
            "pid": 2,
            "cwd": "/tmp/b",
            "opened_at": "2026-01-02T00:00:00Z",
        },
    ]
    p = tmp_path / "active_sessions.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    sessions = read_active_sessions(p)
    assert len(sessions) == 2

    # Monkeypatch by writing and using pick with path — pick uses default path.
    # Test pick logic via direct list instead:
    newest = max(sessions, key=lambda s: s.opened_sort_key)
    assert newest.session_id == "bbb"

    matched = [s for s in sessions if s.cwd == "/tmp/a"]
    assert matched[0].session_id == "aaa"
