#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="$REPO_DIR/.venv/bin/python"
BRIDGE_SCRIPT="$REPO_DIR/bridge.py"
LOG_FILE="$REPO_DIR/bridge.log"

if [ ! -x "$PYTHON_BIN" ]; then
  echo "error: virtualenv not found at $PYTHON_BIN — run ./setup.sh first" >&2
  exit 1
fi

if [ ! -f "$REPO_DIR/.env" ]; then
  echo "error: $REPO_DIR/.env not found — run ./setup.sh and add your Slack tokens first" >&2
  exit 1
fi

OS="$(uname -s)"
if [ "$OS" = "Darwin" ]; then
  LABEL="com.$(whoami).agentic-slack"
  PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
  mkdir -p "$HOME/Library/LaunchAgents"
  cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>$PYTHON_BIN</string>
        <string>$BRIDGE_SCRIPT</string>
    </array>
    <key>WorkingDirectory</key>
    <string>$REPO_DIR</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
        <key>PYTHONUNBUFFERED</key>
        <string>1</string>
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>$LOG_FILE</string>
    <key>StandardErrorPath</key>
    <string>$LOG_FILE</string>
</dict>
</plist>
EOF
  launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$PLIST"
  echo "Installed and started macOS LaunchAgent ($LABEL)"
  echo "Logs:     $LOG_FILE"
  echo "Restart:  launchctl kickstart -k gui/$(id -u)/$LABEL"
  echo "Stop:     launchctl bootout gui/$(id -u) $PLIST"
elif [ "$OS" = "Linux" ]; then
  UNIT_DIR="$HOME/.config/systemd/user"
  UNIT_FILE="$UNIT_DIR/agentic-slack.service"
  mkdir -p "$UNIT_DIR"
  cat > "$UNIT_FILE" <<EOF
[Unit]
Description=agentic-slack Socket Mode bridge
After=network-online.target

[Service]
Type=simple
WorkingDirectory=$REPO_DIR
Environment="PATH=$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
Environment="PYTHONUNBUFFERED=1"
ExecStart=$PYTHON_BIN $BRIDGE_SCRIPT
Restart=always
RestartSec=3
StandardOutput=append:$LOG_FILE
StandardError=append:$LOG_FILE

[Install]
WantedBy=default.target
EOF
  systemctl --user daemon-reload
  systemctl --user enable --now agentic-slack.service
  echo "Installed and started systemd user service (agentic-slack.service)"
  echo "Logs:     $LOG_FILE"
  echo "Restart:  systemctl --user restart agentic-slack.service"
  echo "Stop:     systemctl --user disable --now agentic-slack.service"
else
  echo "Unsupported OS ($OS). Run 'uv run bridge.py' in a terminal or process manager." >&2
  exit 1
fi
