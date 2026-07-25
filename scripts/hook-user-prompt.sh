#!/usr/bin/env bash
# Grok UserPromptSubmit hook → Slack remote mirror
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ -x "$ROOT/.venv/bin/python" ]]; then
  exec "$ROOT/.venv/bin/python" -m grok_slack_bridge.hook_user_prompt
fi
if command -v uv >/dev/null 2>&1; then
  exec uv run --directory "$ROOT" python -m grok_slack_bridge.hook_user_prompt
fi
exec python3 -m grok_slack_bridge.hook_user_prompt
