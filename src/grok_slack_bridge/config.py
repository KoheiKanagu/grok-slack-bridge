from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _expand(path: str) -> Path:
    return Path(os.path.expanduser(path)).resolve()


def _split_csv(value: str | None) -> frozenset[str]:
    if not value or not value.strip():
        return frozenset()
    return frozenset(part.strip() for part in value.split(",") if part.strip())


def _split_args(value: str | None) -> list[str]:
    if not value or not value.strip():
        return []
    return value.split()


def env_flag_true(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Config:
    slack_bot_token: str
    slack_app_token: str | None
    allowed_users: frozenset[str]
    grok_bin: str
    default_cwd: Path
    grok_extra_args: list[str]
    grok_model: str | None
    state_dir: Path
    slack_chunk_size: int
    remote_channel: str | None
    auto_remote: bool

    @classmethod
    def from_env(cls, *, require_app_token: bool = False) -> Config:
        bot = os.environ.get("SLACK_BOT_TOKEN", "").strip()
        app = os.environ.get("SLACK_APP_TOKEN", "").strip() or None
        if not bot:
            raise SystemExit("SLACK_BOT_TOKEN is required (see .env.example)")
        if require_app_token and not app:
            raise SystemExit(
                "SLACK_APP_TOKEN is required to run the Socket Mode bridge "
                "(see .env.example)"
            )

        allowed_users = _split_csv(os.environ.get("SLACK_ALLOWED_USERS"))
        if not allowed_users:
            raise SystemExit(
                "SLACK_ALLOWED_USERS is required (comma-separated Slack user IDs)."
            )

        default_cwd = _expand(
            os.environ.get("GROK_DEFAULT_CWD", str(Path.home()))
        )
        state_dir = _expand(
            os.environ.get("STATE_DIR", "~/.grok/slack-bridge")
        )

        model = os.environ.get("GROK_MODEL", "").strip() or None
        remote_channel = os.environ.get("SLACK_REMOTE_CHANNEL", "").strip() or None
        auto_remote = env_flag_true("AUTO_REMOTE")

        # No auto --always-approve: must opt in via GROK_EXTRA_ARGS
        extra_raw = os.environ.get("GROK_EXTRA_ARGS")
        if extra_raw is None:
            grok_extra_args: list[str] = []
        else:
            grok_extra_args = _split_args(extra_raw)

        return cls(
            slack_bot_token=bot,
            slack_app_token=app,
            allowed_users=allowed_users,
            grok_bin=os.environ.get("GROK_BIN", "grok").strip() or "grok",
            default_cwd=default_cwd,
            grok_extra_args=grok_extra_args,
            grok_model=model,
            state_dir=state_dir,
            slack_chunk_size=int(os.environ.get("SLACK_CHUNK_SIZE", "3500")),
            remote_channel=remote_channel,
            auto_remote=auto_remote,
        )

    def is_user_allowed(self, user_id: str) -> bool:
        return user_id in self.allowed_users


def should_auto_enable_remote(config: Config) -> bool:
    """True when this process should enable remote on SessionStart."""
    if config.auto_remote:
        return True
    if env_flag_true("GROK_SLACK_REMOTE"):
        return True
    return False
