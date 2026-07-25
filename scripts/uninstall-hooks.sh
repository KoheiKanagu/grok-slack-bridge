#!/usr/bin/env bash
# Remove global Grok hooks installed by install-hooks.sh
set -euo pipefail
HOOKS_DIR="${GROK_HOME:-$HOME/.grok}/hooks"
TARGET="$HOOKS_DIR/slack-remote-mirror.json"

if [[ -f "$TARGET" ]]; then
  rm -f "$TARGET"
  echo "Removed: $TARGET"
else
  echo "Not installed: $TARGET"
fi

echo "Restart Grok (new session) so the hook list reloads."
echo "Note: this does not remove the Slack app, .env, or shell aliases."
