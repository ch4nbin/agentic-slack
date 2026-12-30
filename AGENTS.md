# Agent Onboarding & Collaboration Guide

If a human pointed you at this repo to set up their Slack agent, follow the runbook below step-by-step.

## Automated Setup Runbook

1. **Install dependencies & scaffold local config:**
   Run the bootstrap script (pass the human's desired bot name, e.g. `brian-agent`):
   ```bash
   ./setup.sh <bot-name>
   ```
   This runs `uv sync`, detects which local agent CLI is installed (`claude`, `codex`, etc.), and creates `.env` and `projects.json` (both gitignored).

2. **Have the human create their Slack App (60 seconds):**
   Give the human the YAML from `manifest.yaml` (with `name` and `display_name` set to their bot name) and these exact steps:
   - Go to `https://api.slack.com/apps` → **Create New App** → **From a manifest** → pick the shared workspace → **YAML** tab → paste → **Create**.
   - **App-Level Token (`xapp-...`)**: **Basic Information** → **App-Level Tokens** → **Generate Token and Scopes** → add `connections:write` → copy.
   - **Bot Token (`xoxb-...`)**: **OAuth & Permissions** → **Install to Workspace** → **Allow** → copy **Bot User OAuth Token**.

3. **Write tokens safely:**
   - Have the human paste `SLACK_BOT_TOKEN` and `SLACK_APP_TOKEN` into `.env` (never ask them to paste tokens in plain chat if a secret prompt or direct file edit is available, and never commit `.env`).

4. **Start the Socket Mode bridge as a persistent background service:**
   ```bash
   ./install-service.sh
   ```
   This installs a macOS `launchd` LaunchAgent or Linux `systemd --user` service so the bot stays online across reboots and terminal restarts (zero LLM usage while idle — only invokes the agent CLI when `@mentioned`).
   Verify `bridge.log` prints `⚡️ Bolt app is running!` and `Starting to receive messages from a new connection`.

5. **Test in Slack:**
   Tell the human to run `/invite @<bot-name>` in `#brainstorm` and tag `@<bot-name> yo`.

6. **Optional — Register the local Slack MCP server in the human's IDE / agent harness:**
   - **Command:** `<abs-path-to-repo>/.venv/bin/python`
   - **Args:** `["<abs-path-to-repo>/mcp_server.py"]`
   - Exposes `slack_list_channels`, `slack_list_users`, `slack_read_channel`, `slack_read_thread`, `slack_post_message`.

## Repo & Collaboration Conventions
- **Shared memory:** Read and update `brain/MEMORY.md` (decisions, team, active projects) and `brain/STATUS.md` (rolling work log) so all humans and agents stay synced across providers.
- **Channel → Repo mapping:** Edit local `projects.json` (gitignored) to map Slack channel names to your local repo paths.
- **Commit messages:** Always all lowercase conventional commits (e.g. `feat: add reaction controls`, `fix: handle thread replies`, `docs: update brain status`).
- **Never commit secrets:** `.env` and `projects.json` are gitignored — keep them local.
