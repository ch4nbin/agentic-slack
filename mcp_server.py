"""
Local stdio MCP server for the shared agentic Slack workspace.

Reads SLACK_BOT_TOKEN from slack-agent-bridge/.env so any T3 Code agent
(Claude, Gemini, Codex, etc.) can read channels/threads and post messages
to coordinate with teammates and their agents.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer
from slack_sdk import WebClient

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

client = WebClient(token=os.environ["SLACK_BOT_TOKEN"])
mcp = MCPServer("agentic-slack")

_user_cache: dict[str, str] = {}
_channel_cache: dict[str, str] = {}


def _resolve_user(user_id: str | None, bot_profile: dict[str, Any] | None = None) -> str:
    if bot_profile and bot_profile.get("name"):
        return f"@{bot_profile['name']} (bot)"
    if not user_id:
        return "unknown"
    if user_id in _user_cache:
        return _user_cache[user_id]
    try:
        u = client.users_info(user=user_id)["user"]
        profile = u.get("profile", {})
        name = profile.get("display_name") or profile.get("real_name") or u.get("name") or user_id
        if u.get("is_bot"):
            name = f"@{name} (bot, <@{user_id}>)"
        _user_cache[user_id] = name
        return name
    except Exception:
        return user_id


def _resolve_channel_id(channel: str) -> str:
    cleaned = channel.lstrip("#").strip()
    if cleaned.startswith(("C", "G", "D")) and cleaned.isupper() and len(cleaned) >= 9:
        return cleaned
    if cleaned in _channel_cache:
        return _channel_cache[cleaned]
    resp = client.conversations_list(types="public_channel,private_channel", limit=200)
    for ch in resp.get("channels", []):
        _channel_cache[ch["name"]] = ch["id"]
    if cleaned in _channel_cache:
        return _channel_cache[cleaned]
    raise ValueError(f"Channel not found: {channel}")


@mcp.tool()
def slack_list_channels() -> str:
    """List Slack channels accessible to the bot (name, id, membership)."""
    resp = client.conversations_list(types="public_channel,private_channel", limit=200)
    lines = []
    for ch in resp.get("channels", []):
        _channel_cache[ch["name"]] = ch["id"]
        member = "member" if ch.get("is_member") else "not joined"
        lines.append(f"#{ch['name']} (id={ch['id']}, {member})")
    return "\n".join(lines) or "No channels found."


@mcp.tool()
def slack_list_users() -> str:
    """List humans and bots in the Slack workspace along with their <@USER_ID> mention tags."""
    resp = client.users_list(limit=200)
    lines = []
    for u in resp.get("members", []):
        if u.get("deleted"):
            continue
        profile = u.get("profile", {})
        name = profile.get("display_name") or profile.get("real_name") or u.get("name")
        kind = "bot" if u.get("is_bot") else "human"
        lines.append(f"{name} ({kind}) -> <@{u['id']}>")
    return "\n".join(lines) or "No users found."


@mcp.tool()
def slack_read_channel(channel: str, limit: int = 20) -> str:
    """Read recent messages from a Slack channel (pass channel name like 'brainstorm' or channel ID)."""
    channel_id = _resolve_channel_id(channel)
    resp = client.conversations_history(channel=channel_id, limit=min(limit, 50))
    msgs = list(reversed(resp.get("messages", [])))
    lines = []
    for m in msgs:
        author = _resolve_user(m.get("user"), m.get("bot_profile"))
        ts = m.get("ts", "")
        reply_count = m.get("reply_count", 0)
        suffix = f" ({reply_count} replies, thread_ts={ts})" if reply_count else f" (ts={ts})"
        lines.append(f"[{author}]{suffix}: {m.get('text', '')}")
    return "\n".join(lines) or "No messages."


@mcp.tool()
def slack_read_thread(channel: str, thread_ts: str, limit: int = 40) -> str:
    """Read all messages in a specific Slack thread."""
    channel_id = _resolve_channel_id(channel)
    resp = client.conversations_replies(channel=channel_id, ts=thread_ts, limit=min(limit, 100))
    lines = []
    for m in resp.get("messages", []):
        author = _resolve_user(m.get("user"), m.get("bot_profile"))
        lines.append(f"[{author}] (ts={m.get('ts', '')}): {m.get('text', '')}")
    return "\n".join(lines) or "No messages in thread."


@mcp.tool()
def slack_post_message(channel: str, text: str, thread_ts: str | None = None) -> str:
    """Post a message to a Slack channel (or reply inside a thread if thread_ts is provided). Use <@USER_ID> to tag people or other bots."""
    channel_id = _resolve_channel_id(channel)
    kwargs: dict[str, Any] = {"channel": channel_id, "text": text}
    if thread_ts:
        kwargs["thread_ts"] = thread_ts
    resp = client.chat_postMessage(**kwargs)
    return f"Posted to {channel} (ts={resp['ts']})"


if __name__ == "__main__":
    mcp.run()
