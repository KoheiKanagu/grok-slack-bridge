import pytest

from grok_slack_bridge.config import Config


def _base_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test")
    monkeypatch.delenv("GROK_EXTRA_ARGS", raising=False)


def test_empty_allowlist_rejected(monkeypatch: pytest.MonkeyPatch):
    _base_env(monkeypatch)
    monkeypatch.delenv("SLACK_ALLOWED_USERS", raising=False)
    with pytest.raises(SystemExit, match="SLACK_ALLOWED_USERS"):
        Config.from_env()


def test_allowlist_required(monkeypatch: pytest.MonkeyPatch):
    _base_env(monkeypatch)
    monkeypatch.setenv("SLACK_ALLOWED_USERS", "U111,U222")
    cfg = Config.from_env()
    assert cfg.is_user_allowed("U111")
    assert not cfg.is_user_allowed("U999")
    assert cfg.grok_extra_args == []
