"""Grok Stop hook entry: post lastAssistantMessage to Slack if remote is on."""

from __future__ import annotations

import json
import logging
import os
import sys

from .envutil import load_project_env


def main() -> int:
    load_project_env()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    log = logging.getLogger("hook_stop")

    # Set by headless runs from this bridge to avoid double-posting.
    if os.environ.get("GROK_SLACK_MIRROR_SKIP", "").strip() in {"1", "true", "yes"}:
        return 0

    raw = sys.stdin.read()
    if not raw.strip():
        return 0
    try:
        event = json.loads(raw)
    except json.JSONDecodeError:
        log.warning("invalid JSON on stdin")
        return 0

    # Only genuine turn ends
    reason = event.get("reason")
    if reason and reason != "end_turn":
        return 0

    session_id = event.get("sessionId") or event.get("session_id")
    if not session_id:
        return 0

    message = event.get("lastAssistantMessage") or event.get("last_assistant_message") or ""

    try:
        from .config import Config
        from .remote import post_turn_to_mirror

        config = Config.from_env(require_app_token=False)
        posted = post_turn_to_mirror(
            config,
            session_id=str(session_id),
            message=str(message),
            kind="assistant",
        )
        if posted:
            log.info("mirrored stop session=%s chars=%d", session_id, len(message))
    except Exception as exc:  # noqa: BLE001 — hooks must fail open
        log.warning("mirror post failed (fail-open): %s", exc)

    # Never block the stop
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
