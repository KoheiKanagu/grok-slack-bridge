from __future__ import annotations

import logging
from pathlib import Path

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from .active_sessions import pick_active_session
from .config import Config
from .mirror_store import Mirror, MirrorStore
from .session_store import SessionStore, ThreadSession
from .slack_post import add_reaction, post_text_to_thread

log = logging.getLogger(__name__)


class RemoteError(Exception):
    pass


def _client(config: Config) -> WebClient:
    return WebClient(token=config.slack_bot_token)


def resolve_remote_channel(config: Config, client: WebClient) -> str:
    if config.remote_channel:
        return config.remote_channel
    raise RemoteError(
        "SLACK_REMOTE_CHANNEL is required (public channel ID, e.g. C…). "
        "Invite the bot to that channel."
    )


def remote_on(
    config: Config,
    *,
    session_id: str | None = None,
    cwd: Path | None = None,
) -> Mirror:
    """Enable remote mirror for the current (or specified) Grok session."""
    active = pick_active_session(cwd=cwd, session_id=session_id)
    if session_id and not active:
        # Allow attaching by id even if not in active_sessions (TUI closed)
        if not cwd:
            raise RemoteError(
                f"session {session_id} is not in active_sessions.json; "
                "pass --cwd for a closed session"
            )
        sid = session_id
        session_cwd = str(cwd.resolve())
    elif active:
        sid = active.session_id
        session_cwd = active.cwd or str((cwd or config.default_cwd).resolve())
    else:
        raise RemoteError(
            "No active Grok session found. Open a Grok TUI session first, "
            "or pass --session-id and --cwd."
        )

    client = _client(config)
    channel = resolve_remote_channel(config, client)
    store = MirrorStore(config.state_dir)

    existing = store.get_enabled(sid)
    if existing:
        # Already on — stay quiet (no spam)
        log.info("remote already on session=%s", sid)
        return existing

    # One short status line only — no how-to every time
    text = f"📡 remote ON · `{sid}` · `{session_cwd}`"
    try:
        resp = client.chat_postMessage(channel=channel, text=text)
    except SlackApiError as exc:
        raise RemoteError(f"chat_postMessage failed: {exc.response.get('error')}") from exc

    thread_ts = resp["ts"]
    owner = sorted(config.allowed_users)[0] if config.allowed_users else None
    mirror = Mirror(
        session_id=sid,
        cwd=session_cwd,
        channel=channel,
        thread_ts=thread_ts,
        enabled=True,
        owner_user_id=owner,
    )
    store.upsert(mirror)

    # So the Socket Mode bridge treats this thread as a known session
    sessions = SessionStore(config.state_dir)
    sessions.upsert(
        ThreadSession(
            channel=channel,
            thread_ts=thread_ts,
            session_id=sid,
            cwd=session_cwd,
            owner_user_id=owner or "remote",
        )
    )

    log.info("remote on session=%s channel=%s thread=%s", sid, channel, thread_ts)
    return mirror


def remote_off(
    config: Config,
    *,
    session_id: str | None = None,
) -> list[Mirror]:
    store = MirrorStore(config.state_dir)
    client = _client(config)
    disabled = store.disable(session_id)
    for m in disabled:
        try:
            client.chat_postMessage(
                channel=m.channel,
                thread_ts=m.thread_ts,
                text="📡 remote OFF",
            )
        except SlackApiError as exc:
            log.warning("failed to post remote off notice: %s", exc)
    return disabled


def remote_status(config: Config) -> list[Mirror]:
    return MirrorStore(config.state_dir).list_enabled()


def post_turn_to_mirror(
    config: Config,
    *,
    session_id: str,
    message: str,
    kind: str = "assistant",
) -> bool:
    """
    Post a turn message to the mirror thread if remote is enabled.
    Returns True if posted.
    """
    mirror = MirrorStore(config.state_dir).get_enabled(session_id)
    if not mirror:
        return False
    if not message or not message.strip():
        message = "_(empty message)_"

    if kind == "assistant":
        text = message
    elif kind == "user":
        text = f"*You*\n{message}"
    else:
        text = message

    client = _client(config)
    first_ts = post_text_to_thread(
        client,
        config=config,
        channel=mirror.channel,
        thread_ts=mirror.thread_ts,
        text=text,
    )
    if first_ts and kind == "assistant":
        add_reaction(
            client,
            channel=mirror.channel,
            timestamp=first_ts,
            name="white_check_mark",
        )
    return True
