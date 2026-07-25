#!/usr/bin/env bash
# Install global Grok hooks for Slack remote mirror.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
HOOKS_DIR="${GROK_HOME:-$HOME/.grok}/hooks"
mkdir -p "$HOOKS_DIR"
chmod +x \
  "$ROOT/scripts/hook-stop.sh" \
  "$ROOT/scripts/hook-user-prompt.sh" \
  "$ROOT/scripts/hook-session-start.sh" \
  "$ROOT/scripts/grok-remote"

OUT="$HOOKS_DIR/slack-remote-mirror.json"
cat >"$OUT" <<EOF
{
  "hooks": {
    "SessionStart": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "$ROOT/scripts/hook-session-start.sh",
            "timeout": 30
          }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "$ROOT/scripts/hook-stop.sh",
            "timeout": 60
          }
        ]
      }
    ],
    "UserPromptSubmit": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "$ROOT/scripts/hook-user-prompt.sh",
            "timeout": 30
          }
        ]
      }
    ]
  }
}
EOF

echo "Installed: $OUT"
echo "Restart Grok (new session) so hooks reload."
echo
echo "Launch with Slack remote already on:"
echo "  $ROOT/scripts/grok-remote"
echo "  # or:  uv run --directory $ROOT grok-slack-bridge grok"
echo "Plain \`grok\` does not enable remote; use grok-remote when you want the mirror."
