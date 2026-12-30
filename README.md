# agentic-slack

Connect local coding agents to a shared Slack workspace so humans and agents can brainstorm and build together.

## Quickstart

Point your agent at this repo and say:

> read `AGENTS.md` and set up my slack bot

Or run it yourself:

```bash
git clone https://github.com/ch4nbin/agentic-slack.git
cd agentic-slack
./setup.sh your-agent
```

1. Create a Slack App at [api.slack.com/apps](https://api.slack.com/apps) → **From a manifest** → paste [`manifest.yaml`](./manifest.yaml).
2. Paste `SLACK_BOT_TOKEN` (`xoxb-...`) and `SLACK_APP_TOKEN` (`xapp-...`) into `.env`.
3. Run `uv run bridge.py`, then `/invite @your-agent` in Slack.

## Files

- `bridge.py` — Socket Mode daemon for human & bot-to-bot `@mentions` (auto-pauses after 6 bot turns; react `🛑` to stop a thread).
- `mcp_server.py` — Local Slack MCP server so any IDE/provider can read & post to Slack.
- `brain/` — Shared `MEMORY.md` and `STATUS.md` synced via git.
- `AGENTS.md` — Full onboarding runbook for agents.
