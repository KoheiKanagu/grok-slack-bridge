"""Grok SessionStart hook: auto-enable Slack remote when launched with remote."""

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
    log = logging.getLogger("hook_session_start")

    raw = sys.stdin.read()
    if not raw.strip():
        return 0
    try:
        event = json.loads(raw)
    except json.JSONDecodeError:
        return 0

    try:
        from .config import Config, should_auto_enable_remote
        from .remote import RemoteError, remote_on

        config = Config.from_env(require_app_token=False)
        if not should_auto_enable_remote(config):
            return 0

        session_id = event.get("sessionId") or event.get("session_id")
        if not session_id:
            log.warning("SessionStart: missing sessionId")
            return 0

        cwd_raw = (
            event.get("cwd")
            or event.get("workspaceRoot")
            or event.get("workspace_root")
        )
        cwd = Path(cwd_raw).expanduser() if cwd_raw else None

        try:
            mirror = remote_on(
                config,
                session_id=str(session_id),
                cwd=cwd,
            )
            log.info(
                "auto remote ON session=%s thread=%s",
                mirror.session_id,
                mirror.thread_ts,
            )
        except RemoteError as exc:
            log.warning("auto remote on failed: %s", exc)
    except Exception as exc:  # noqa: BLE001 — hooks fail-open
        log.warning("session start hook failed: %s", exc)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
