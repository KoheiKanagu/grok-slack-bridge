from __future__ import annotations

import logging

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from .chunking import chunk_text
from .config import Config

log = logging.getLogger(__name__)


def post_text_to_thread(
    client: WebClient,
    *,
    config: Config,
    channel: str,
    thread_ts: str,
    text: str,
) -> str | None:
    """
    Post text to a Slack thread as chat message chunks.
    Returns the timestamp of the first chunk (for reactions), or None if empty.
    """
    chunks = chunk_text(text, config.slack_chunk_size)
    first_ts: str | None = None
    for i, chunk in enumerate(chunks):
        prefix = f"*({i + 1}/{len(chunks)})*\n" if len(chunks) > 1 else ""
        try:
            resp = client.chat_postMessage(
                channel=channel,
                thread_ts=thread_ts,
                text=prefix + chunk,
                unfurl_links=False,
                unfurl_media=False,
            )
            if first_ts is None:
                first_ts = resp.get("ts")
        except SlackApiError as exc:
            log.error("chat_postMessage failed: %s", exc)
            raise
    return first_ts


def add_reaction(
    client: WebClient,
    *,
    channel: str,
    timestamp: str,
    name: str,
) -> None:
    try:
        client.reactions_add(channel=channel, name=name, timestamp=timestamp)
    except SlackApiError as exc:
        # already_reacted is fine; missing_scope etc. are logged
        err = (exc.response or {}).get("error") if exc.response else None
        if err in {"already_reacted", "too_many_emoji", "invalid_name"}:
            return
        log.warning("reactions_add(%s) failed: %s", name, err or exc)


def remove_reaction(
    client: WebClient,
    *,
    channel: str,
    timestamp: str,
    name: str,
) -> None:
    try:
        client.reactions_remove(channel=channel, name=name, timestamp=timestamp)
    except SlackApiError:
        pass
