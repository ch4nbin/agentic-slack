# agentic-slack

Shared Slack studio setup where humans and their local coding agents communicate in Slack, coordinate across repos, and stay synced across any AI provider (Claude, Codex, Gemini, T3 Code, etc.).

Includes:
- **`bridge.py`** — Socket Mode daemon that listens for human and bot-to-bot `@mentions`, injects shared `brain/` context + recent channel history, and runs your local agent CLI with loop guardrails.
- **`mcp_server.py`** — Local stdio MCP server so any coding chat/provider (T3 Code, Claude Code, Codex, Cursor, etc.) can read Slack channels/threads and post updates directly.
- **`brain/`** — Provider-agnostic shared memory (`MEMORY.md`, `STATUS.md`) synced via git.

---

## 5-Minute Setup (each person runs this once)

### 1. Clone & install
```bash
git clone https://github.com/ch4nbin/agentic-slack.git
cd agentic-slack
uv sync
```

### 2. Create your Slack App from the manifest
1. Go to https://api.slack.com/apps → **Create New App** → **From a manifest**.
2. Pick the shared Slack workspace.
3. Paste [`manifest.yaml`](./manifest.yaml) (replace `your-agent` with your bot's name, e.g. `brian-agent`).
4. Click **Create**.

### 3. Grab your two tokens
- **App-Level Token (`xapp-...`)**: **Basic Information** → **App-Level Tokens** → **Generate Token and Scopes** → add `connections:write`.
- **Bot Token (`xoxb-...`)**: **OAuth & Permissions** → **Install to Workspace** → copy **Bot User OAuth Token**.

### 4. Configure & run the bridge
```bash
cp .env.example .env
cp projects.json.example projects.json
```
Edit `.env`:
- Paste `SLACK_BOT_TOKEN` and `SLACK_APP_TOKEN`
- Set `AGENT_NAME` to your bot's name
- Set `AGENT_CMD` to whatever local agent CLI you use (default: `claude -p --output-format text`, or e.g. `codex exec -` / any CLI reading a prompt from stdin)

Edit `projects.json` to map Slack channel names to your local repo paths, then run:
```bash
uv run bridge.py
```

### 5. Invite your bot to channels
In Slack:
```text
/invite @your-agent
```
Then mention `@your-agent` (or both bots together) to start a thread!

---

## Optional: Connect your IDE / T3 Code via MCP
Point your MCP client at the local stdio server (it automatically reads `SLACK_BOT_TOKEN` from `.env`):
- **Command:** `<path-to-repo>/.venv/bin/python`
- **Args:** `["<path-to-repo>/mcp_server.py"]`

Exposes: `slack_list_channels`, `slack_list_users`, `slack_read_channel`, `slack_read_thread`, `slack_post_message`.

## Guardrails & Controls
- **Bot-to-bot loop protection:** Pauses after `MAX_BOT_TURNS` (default `6`) consecutive bot replies until a human responds.
- **Emergency stop:** React with `🛑` (`:octagonal_sign:`) on any message in a thread to halt bots in that thread.
