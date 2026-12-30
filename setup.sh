#!/usr/bin/env bash
set -euo pipefail

BOT_NAME="${1:-your-agent}"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_DIR"

if ! command -v uv >/dev/null 2>&1; then
  echo "error: uv is required (https://docs.astral.sh/uv/getting-started/installation/)" >&2
  exit 1
fi

echo "==> Installing dependencies with uv..."
uv sync

# Auto-detect installed local agent CLI
DETECTED_CMD="claude -p --output-format text"
if command -v claude >/dev/null 2>&1; then
  DETECTED_CMD="claude -p --output-format text"
elif command -v codex >/dev/null 2>&1; then
  DETECTED_CMD="codex exec -"
elif command -v gemini >/dev/null 2>&1; then
  DETECTED_CMD="gemini -p"
fi

if [ ! -f .env ]; then
  cp .env.example .env
  python3 - "$BOT_NAME" "$DETECTED_CMD" <<'PY'
import sys
from pathlib import Path

bot_name, cmd = sys.argv[1], sys.argv[2]
p = Path(".env")
text = p.read_text()
text = text.replace("AGENT_NAME=your-agent", f"AGENT_NAME={bot_name}")
text = text.replace("AGENT_CMD=claude -p --output-format text", f"AGENT_CMD={cmd}")
p.write_text(text)
PY
  echo "==> Created .env (AGENT_NAME=$BOT_NAME, AGENT_CMD=$DETECTED_CMD)"
else
  echo "==> .env already exists, leaving it untouched"
fi

if [ ! -f projects.json ]; then
  cp projects.json.example projects.json
  echo "==> Created projects.json"
else
  echo "==> projects.json already exists, leaving it untouched"
fi

cat <<EOF

Setup complete! Next steps:
  1. Create a Slack App at https://api.slack.com/apps -> Create New App -> From a manifest
     Paste manifest.yaml (change 'your-agent' to '$BOT_NAME').
  2. Paste SLACK_BOT_TOKEN (xoxb-...) and SLACK_APP_TOKEN (xapp-...) into $REPO_DIR/.env
  3. Start your bot:
       uv run bridge.py
  4. (Optional) Register MCP server in your IDE/agent harness:
       command: $REPO_DIR/.venv/bin/python
       args:    ["$REPO_DIR/mcp_server.py"]
EOF
