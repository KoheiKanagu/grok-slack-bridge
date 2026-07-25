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
    allow_all_users: bool
    grok_bin: str
    default_cwd: Path
    cwd_allow_roots: tuple[Path, ...]
    grok_extra_args: list[str]
    grok_model: str | None
    state_dir: Path
    slack_chunk_size: int
    remote_channel: str | None
    mirror_user_prompts: bool
    auto_remote: bool
    strict_thread_owner: bool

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

        allow_all = env_flag_true("ALLOW_ALL_USERS")
        allowed_users = _split_csv(os.environ.get("SLACK_ALLOWED_USERS"))
        if not allowed_users and not allow_all:
            raise SystemExit(
                "SLACK_ALLOWED_USERS is required (comma-separated Slack user IDs). "
                "Refusing empty allowlist. For personal testing only, set "
                "ALLOW_ALL_USERS=1 (any workspace member can drive Grok)."
            )

        default_cwd = _expand(
            os.environ.get("GROK_DEFAULT_CWD", str(Path.home()))
        )
        extra_roots = tuple(
            _expand(p) for p in _split_csv(os.environ.get("CWD_ALLOW_ROOTS"))
        )
        # Always allow default_cwd as a root
        cwd_roots = (default_cwd, *extra_roots)

        state_dir = _expand(
            os.environ.get("STATE_DIR", "~/.grok/slack-bridge")
        )

        model = os.environ.get("GROK_MODEL", "").strip() or None
        remote_channel = os.environ.get("SLACK_REMOTE_CHANNEL", "").strip() or None
        # Default off: prompts may contain secrets; opt in explicitly
        mirror_user = env_flag_true("MIRROR_USER_PROMPTS")
        auto_remote = env_flag_true("AUTO_REMOTE")
        strict_owner = env_flag_true("STRICT_THREAD_OWNER")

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
            allow_all_users=allow_all,
            grok_bin=os.environ.get("GROK_BIN", "grok").strip() or "grok",
            default_cwd=default_cwd,
            cwd_allow_roots=cwd_roots,
            grok_extra_args=grok_extra_args,
            grok_model=model,
            state_dir=state_dir,
            slack_chunk_size=int(os.environ.get("SLACK_CHUNK_SIZE", "3500")),
            remote_channel=remote_channel,
            mirror_user_prompts=mirror_user,
            auto_remote=auto_remote,
            strict_thread_owner=strict_owner,
        )

    def is_user_allowed(self, user_id: str) -> bool:
        if self.allow_all_users:
            return True
        return user_id in self.allowed_users

    def is_cwd_allowed(self, path: Path) -> bool:
        """True if path is under one of the configured allow roots."""
        try:
            resolved = path.expanduser().resolve()
        except OSError:
            return False
        if not resolved.is_dir():
            return False
        for root in self.cwd_allow_roots:
            try:
                resolved.relative_to(root.resolve())
                return True
            except ValueError:
                continue
        return False


def should_auto_enable_remote(config: Config) -> bool:
    """True when this process should enable remote on SessionStart."""
    if config.auto_remote:
        return True
    if env_flag_true("GROK_SLACK_REMOTE"):
        return True
    return False
