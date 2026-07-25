#!/usr/bin/env bash
# Grok SessionStart hook → auto remote when GROK_SLACK_REMOTE=1 (grok-remote)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ -x "$ROOT/.venv/bin/python" ]]; then
  exec "$ROOT/.venv/bin/python" -m grok_slack_bridge.hook_session_start
fi
if command -v uv >/dev/null 2>&1; then
  exec uv run --directory "$ROOT" python -m grok_slack_bridge.hook_session_start
fi
exec python3 -m grok_slack_bridge.hook_session_start
