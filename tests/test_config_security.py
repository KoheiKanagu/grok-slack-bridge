import os
from pathlib import Path

import pytest

from grok_slack_bridge.config import Config


def _base_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test")
    monkeypatch.delenv("ALLOW_ALL_USERS", raising=False)
    monkeypatch.delenv("GROK_EXTRA_ARGS", raising=False)
    monkeypatch.delenv("MIRROR_USER_PROMPTS", raising=False)
    monkeypatch.delenv("CWD_ALLOW_ROOTS", raising=False)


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
    assert cfg.mirror_user_prompts is False


def test_allow_all_users_flag(monkeypatch: pytest.MonkeyPatch):
    _base_env(monkeypatch)
    monkeypatch.delenv("SLACK_ALLOWED_USERS", raising=False)
    monkeypatch.setenv("ALLOW_ALL_USERS", "1")
    cfg = Config.from_env()
    assert cfg.is_user_allowed("Uanyone")


def test_cwd_allow_roots(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    _base_env(monkeypatch)
    monkeypatch.setenv("SLACK_ALLOWED_USERS", "U1")
    root = tmp_path / "proj"
    root.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.setenv("GROK_DEFAULT_CWD", str(root))
    cfg = Config.from_env()
    sub = root / "sub"
    sub.mkdir()
    assert cfg.is_cwd_allowed(root)
    assert cfg.is_cwd_allowed(sub)
    assert not cfg.is_cwd_allowed(other)
