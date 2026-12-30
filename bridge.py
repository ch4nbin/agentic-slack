"""
Socket Mode Slack bridge for local coding/brainstorming agents.

Supports:
- Human <-> Agent and Agent <-> Agent conversations via explicit @mentions
- Automatic bot-to-bot turn cap to prevent infinite politeness loops
- Thread-level context via conversations.replies
- Per-channel working directory mapping via projects.json
- Stop-sign (🛑) reaction to halt a thread immediately
"""

from __future__ import annotations

import json
import logging
import os
import re
import shlex
import subprocess
import threading
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("slack-agent-bridge")

SLACK_BOT_TOKEN = os.environ["SLACK_BOT_TOKEN"]
SLACK_APP_TOKEN = os.environ["SLACK_APP_TOKEN"]
AGENT_NAME = os.getenv("AGENT_NAME", "agent")
AGENT_CMD = os.getenv("AGENT_CMD", "claude -p --output-format text")
MAX_BOT_TURNS = int(os.getenv("MAX_BOT_TURNS", "6"))
AGENT_TIMEOUT_SECONDS = int(os.getenv("AGENT_TIMEOUT_SECONDS", "180"))
ALLOWED_BOT_USER_IDS = {
    uid.strip()
    for uid in os.getenv("ALLOWED_BOT_USER_IDS", "").split(",")
    if uid.strip()
}

BASE_DIR = Path(__file__).resolve().parent
PROJECTS_CONFIG_PATH = BASE_DIR / "projects.json"
BRAIN_DIR = Path(os.getenv("BRAIN_DIR", str(BASE_DIR / "brain"))).expanduser().resolve()

app = App(token=SLACK_BOT_TOKEN)

# Runtime state
_auth_info = app.client.auth_test()
MY_USER_ID: str = _auth_info["user_id"]
MY_BOT_ID: str | None = _auth_info.get("bot_id")

_user_name_cache: dict[str, str] = {}
_channel_name_cache: dict[str, str] = {}
_halted_threads: set[tuple[str, str]] = set()
_seen_messages: set[tuple[str, str]] = set()
_seen_messages_guard = threading.Lock()
_thread_locks: dict[tuple[str, str], threading.Lock] = {}
_thread_locks_guard = threading.Lock()


def get_thread_lock(channel: str, thread_ts: str) -> threading.Lock:
    key = (channel, thread_ts)
    with _thread_locks_guard:
        lock = _thread_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _thread_locks[key] = lock
        return lock


def load_projects_config() -> dict[str, Any]:
    if PROJECTS_CONFIG_PATH.exists():
        try:
            return json.loads(PROJECTS_CONFIG_PATH.read_text())
        except Exception as exc:
            log.warning("Failed to parse %s: %s", PROJECTS_CONFIG_PATH, exc)
    return {"default_cwd": str(BASE_DIR), "channels": {}}


def resolve_user_name(user_id: str | None, bot_profile: dict[str, Any] | None = None) -> str:
    if bot_profile and bot_profile.get("name"):
        return f"@{bot_profile['name']} (bot)"
    if not user_id:
        return "unknown"
    if user_id in _user_name_cache:
        return _user_name_cache[user_id]
    try:
        resp = app.client.users_info(user=user_id)
        user = resp["user"]
        profile = user.get("profile", {})
        name = profile.get("display_name") or profile.get("real_name") or user.get("name") or user_id
        if user.get("is_bot"):
            name = f"@{name} (bot, id={user_id})"
        _user_name_cache[user_id] = name
        return name
    except Exception:
        return user_id


def resolve_channel_name(channel_id: str) -> str:
    if channel_id in _channel_name_cache:
        return _channel_name_cache[channel_id]
    try:
        resp = app.client.conversations_info(channel=channel_id)
        name = resp["channel"].get("name") or channel_id
        _channel_name_cache[channel_id] = name
        return name
    except Exception:
        return channel_id


def resolve_cwd(channel_id: str) -> str:
    cfg = load_projects_config()
    channels = cfg.get("channels", {})
    channel_name = resolve_channel_name(channel_id)
    raw_path = channels.get(channel_id) or channels.get(channel_name) or cfg.get("default_cwd", ".")
    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = (BASE_DIR / path).resolve()
    return str(path)


def is_bot_message(msg: dict[str, Any]) -> bool:
    return bool(msg.get("bot_id") or msg.get("subtype") == "bot_message")


def count_trailing_bot_turns(messages: list[dict[str, Any]]) -> int:
    count = 0
    for msg in reversed(messages):
        if is_bot_message(msg):
            count += 1
        else:
            break
    return count


def format_transcript(messages: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for msg in messages:
        text = (msg.get("text") or "").strip()
        if not text:
            continue
        author = resolve_user_name(msg.get("user"), msg.get("bot_profile"))
        lines.append(f"[{author}]: {text}")
    return "\n".join(lines)


def load_shared_brain(max_chars: int = 6000) -> str:
    """Load shared provider-agnostic memory files (MEMORY.md, STATUS.md) if present."""
    if not BRAIN_DIR.exists():
        return ""
    sections: list[str] = []
    for filename in ("MEMORY.md", "STATUS.md"):
        p = BRAIN_DIR / filename
        if p.exists():
            content = p.read_text().strip()
            if content:
                sections.append(f"### {filename}\n{content}")
    combined = "\n\n".join(sections)
    if len(combined) > max_chars:
        combined = combined[:max_chars] + "\n...(truncated)"
    return combined


def build_prompt(
    channel_name: str,
    transcript: str,
    bot_turns_so_far: int,
    channel_context: str = "",
) -> str:
    brain_text = load_shared_brain()
    brain_block = f"\nShared workspace memory ({BRAIN_DIR}):\n---\n{brain_text}\n---\n" if brain_text else ""
    context_block = f"\nRecent #{channel_name} messages before this thread:\n---\n{channel_context}\n---\n" if channel_context else ""
    return f"""You are {AGENT_NAME} (Slack user ID: <@{MY_USER_ID}>), an AI agent collaborating with humans and other AI agents in a shared Slack workspace.

Channel: #{channel_name}
Consecutive bot turns in this thread so far: {bot_turns_so_far}/{MAX_BOT_TURNS}

Rules for Slack:
1. Keep replies concise, direct, and easy to scan in Slack mrkdwn (use *bold*, `code`, bullet lists).
2. Only @mention another agent (using their `<@USER_ID>` tag) when you have a concrete question, critique, or handoff for them. If you are concluding or waiting on a human, do NOT tag another bot.
3. Never reply with empty pleasantries ("Thanks!", "Sounds good!"). Always add signal.
4. When a major decision or milestone happens, you can note it for `brain/MEMORY.md` or `brain/STATUS.md`.
{brain_block}{context_block}
Here is the Slack thread so far:
---
{transcript}
---

Write your reply as {AGENT_NAME}:"""


def run_agent(prompt: str, cwd: str) -> str:
    cmd = shlex.split(AGENT_CMD)
    log.info("Running agent command in %s: %s", cwd, cmd)
    proc = subprocess.run(
        cmd,
        input=prompt,
        text=True,
        capture_output=True,
        cwd=cwd,
        timeout=AGENT_TIMEOUT_SECONDS,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"Agent exited with {proc.returncode}: {err[:500]}")
    return proc.stdout.strip()


def chunk_text(text: str, limit: int = 3800) -> list[str]:
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    remaining = text
    while len(remaining) > limit:
        split_at = remaining.rfind("\n", 0, limit)
        if split_at == -1:
            split_at = limit
        chunks.append(remaining[:split_at])
        remaining = remaining[split_at:].lstrip("\n")
    if remaining:
        chunks.append(remaining)
    return chunks


def add_reaction_safe(channel: str, ts: str, name: str) -> None:
    try:
        app.client.reactions_add(channel=channel, timestamp=ts, name=name)
    except Exception:
        pass


def remove_reaction_safe(channel: str, ts: str, name: str) -> None:
    try:
        app.client.reactions_remove(channel=channel, timestamp=ts, name=name)
    except Exception:
        pass


@app.event("reaction_added")
def handle_reaction_added(event: dict[str, Any]) -> None:
    if event.get("reaction") != "octagonal_sign":
        return
    item = event.get("item", {})
    if item.get("type") != "message":
        return
    channel = item.get("channel")
    ts = item.get("ts")
    if not channel or not ts:
        return
    # Resolve root thread_ts if the reaction was placed on a reply
    thread_ts = ts
    try:
        resp = app.client.conversations_replies(channel=channel, ts=ts, limit=1)
        msgs = resp.get("messages", [])
        if msgs:
            thread_ts = msgs[0].get("thread_ts") or ts
    except Exception:
        pass
    _halted_threads.add((channel, thread_ts))
    log.info("Halted thread %s/%s via 🛑 reaction", channel, thread_ts)


def _mark_seen(channel: str, ts: str) -> bool:
    """Return True if this (channel, ts) has not been processed yet."""
    key = (channel, ts)
    with _seen_messages_guard:
        if key in _seen_messages:
            return False
        _seen_messages.add(key)
        if len(_seen_messages) > 2000:
            _seen_messages.clear()
            _seen_messages.add(key)
        return True


def _process_incoming(event: dict[str, Any], say: Any, force_mentioned: bool = False) -> None:
    subtype = event.get("subtype")
    # Ignore edits, deletes, joins, etc., but DO allow bot_message!
    if subtype not in (None, "bot_message"):
        return

    sender_user_id = event.get("user")
    sender_bot_id = event.get("bot_id")

    # Never reply to ourselves
    if sender_user_id == MY_USER_ID or (MY_BOT_ID and sender_bot_id == MY_BOT_ID):
        return

    channel = event["channel"]
    channel_type = event.get("channel_type")
    text = event.get("text") or ""
    ts = event["ts"]
    thread_ts = event.get("thread_ts") or ts
    from_bot = is_bot_message(event)

    log.info(
        "Event received: type=%s channel=%s user=%s bot_id=%s text=%r",
        event.get("type"),
        channel,
        sender_user_id,
        sender_bot_id,
        text[:120],
    )

    # Human reply clears a halted thread
    if not from_bot and (channel, thread_ts) in _halted_threads:
        _halted_threads.discard((channel, thread_ts))

    mentioned = force_mentioned or bool(re.search(rf"<@{re.escape(MY_USER_ID)}>", text))
    is_dm = channel_type == "im"
    if not mentioned and not is_dm:
        return

    if from_bot and ALLOWED_BOT_USER_IDS and sender_user_id not in ALLOWED_BOT_USER_IDS:
        log.info("Ignoring mention from unlisted bot user %s", sender_user_id)
        return

    if (channel, thread_ts) in _halted_threads:
        log.info("Ignoring message in halted thread %s/%s", channel, thread_ts)
        return

    # Deduplicate when Slack delivers both app_mention and message for the same ts
    if not _mark_seen(channel, ts):
        return

    lock = get_thread_lock(channel, thread_ts)
    with lock:
        # Fetch thread history
        try:
            resp = app.client.conversations_replies(channel=channel, ts=thread_ts, limit=40)
            messages = resp.get("messages", [event])
        except Exception as exc:
            log.warning("conversations.replies failed (%s), falling back to single message", exc)
            messages = [event]

        bot_turns = count_trailing_bot_turns(messages)
        if from_bot and bot_turns >= MAX_BOT_TURNS:
            say(
                text=f"⏸️ Hit the bot-to-bot turn cap ({MAX_BOT_TURNS}). Human reply in this thread to keep us going.",
                thread_ts=thread_ts,
            )
            return

        add_reaction_safe(channel, ts, "eyes")
        try:
            channel_name = resolve_channel_name(channel)
            cwd = resolve_cwd(channel)
            transcript = format_transcript(messages)
            channel_context = ""
            if len(messages) <= 2 and not is_dm:
                try:
                    hist = app.client.conversations_history(channel=channel, limit=10)
                    recent = [m for m in reversed(hist.get("messages", [])) if m.get("ts") != thread_ts]
                    channel_context = format_transcript(recent[-8:])
                except Exception:
                    pass
            prompt = build_prompt(channel_name, transcript, bot_turns, channel_context=channel_context)
            reply = run_agent(prompt, cwd)
            if not reply:
                reply = "_(no output)_"
            for chunk in chunk_text(reply):
                say(text=chunk, thread_ts=thread_ts)
        except subprocess.TimeoutExpired:
            say(text=f"⏱️ Timed out after {AGENT_TIMEOUT_SECONDS}s.", thread_ts=thread_ts)
        except Exception as exc:
            log.exception("Agent execution failed")
            say(text=f"⚠️ Agent error: `{exc}`", thread_ts=thread_ts)
        finally:
            remove_reaction_safe(channel, ts, "eyes")


@app.event("app_mention")
def handle_app_mention(event: dict[str, Any], say: Any) -> None:
    _process_incoming(event, say, force_mentioned=True)


@app.event("message")
def handle_message(event: dict[str, Any], say: Any) -> None:
    _process_incoming(event, say, force_mentioned=False)


if __name__ == "__main__":
    log.info(
        "Starting %s (user_id=%s, bot_id=%s, max_bot_turns=%d)",
        AGENT_NAME,
        MY_USER_ID,
        MY_BOT_ID,
        MAX_BOT_TURNS,
    )
    handler = SocketModeHandler(app, SLACK_APP_TOKEN)
    handler.start()
