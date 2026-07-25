"""Grok UserPromptSubmit hook: remote on/off commands + optional user mirror."""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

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
    cwd_raw = event.get("cwd") or event.get("workspaceRoot") or event.get("workspace_root")
    cwd = Path(cwd_raw).expanduser() if cwd_raw else None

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

    normalized = " ".join(prompt.lower().split())

    try:
        from .config import Config
        from .remote import RemoteError, post_turn_to_mirror, remote_off, remote_on

        config = Config.from_env(require_app_token=False)

        # In-TUI control words (no need to leave the terminal)
        if normalized in {"remote", "remote on", "!remote", "!remote on"}:
            if not session_id:
                log.warning("remote on: missing sessionId in hook payload")
                return 0
            try:
                mirror = remote_on(
                    config,
                    session_id=str(session_id),
                    cwd=cwd,
                )
                log.info(
                    "remote ON via TUI session=%s thread=%s",
                    mirror.session_id,
                    mirror.thread_ts,
                )
            except RemoteError as exc:
                log.warning("remote on failed: %s", exc)
            return 0

        if normalized in {"remote off", "!remote off"}:
            disabled = remote_off(
                config,
                session_id=str(session_id) if session_id else None,
            )
            log.info("remote OFF via TUI count=%d", len(disabled))
            return 0

        if not session_id:
            return 0
        if not config.mirror_user_prompts:
            return 0

        posted = post_turn_to_mirror(
            config,
            session_id=str(session_id),
            message=prompt,
            kind="user",
        )
        if posted:
            log.info("mirrored user prompt session=%s chars=%d", session_id, len(prompt))
    except Exception as exc:  # noqa: BLE001
        log.warning("user prompt hook failed (fail-open): %s", exc)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
