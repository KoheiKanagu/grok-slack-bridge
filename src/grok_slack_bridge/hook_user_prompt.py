"""Grok UserPromptSubmit hook: always mirror user text when remote is on."""

from __future__ import annotations

import json
import logging
import sys

from .envutil import load_project_env


def main() -> int:
    load_project_env()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    log = logging.getLogger("hook_user_prompt")

    raw = sys.stdin.read()
    if not raw.strip():
        return 0
    try:
        event = json.loads(raw)
    except json.JSONDecodeError:
        return 0

    session_id = event.get("sessionId") or event.get("session_id")
    if not session_id:
        return 0

    prompt = (
        event.get("prompt")
        or event.get("userPrompt")
        or event.get("text")
        or event.get("message")
        or ""
    )
    if isinstance(prompt, dict):
        prompt = prompt.get("text") or prompt.get("content") or str(prompt)
    prompt = str(prompt).strip()
    if not prompt:
        return 0

    try:
        from .config import Config
        from .remote import post_turn_to_mirror

        config = Config.from_env(require_app_token=False)
        posted = post_turn_to_mirror(
            config,
            session_id=str(session_id),
            message=prompt,
            kind="user",
        )
        if posted:
            log.info("mirrored user prompt session=%s chars=%d", session_id, len(prompt))
    except Exception as exc:  # noqa: BLE001 — hooks fail-open
        log.warning("user prompt mirror failed (fail-open): %s", exc)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
