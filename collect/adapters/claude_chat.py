#!/usr/bin/env python3

"""Claude chat adapter. Reads a claude.ai account export.

Source: input/<account>/claude_chat/, holding the zips from Settings >
Privacy > Export data (left zipped; they are read in place). Structure
verified on 2026-12-05 against export manifest version 1.0:

- conversations-NNN.zip contains conversations.json: a list of
  {uuid, name, summary, created_at, updated_at, account: {uuid},
  chat_messages: [...]}.
- Each message is {uuid, text, content: [blocks], sender ("human" or
  "assistant"), created_at, updated_at, attachments, files,
  parent_message_uuid}. Timestamps are UTC.
- Content blocks have a type: text, thinking, tool_use (with name),
  tool_result, image, document, injected_prompt_block, token_budget.
  text, thinking and tool blocks carry start_timestamp / stop_timestamp.
- A "human" message is counted as typed only if it has text. Human
  messages holding just an injected_prompt_block or a tool_result were
  not typed by the person.
- Edited messages create branches (parent_message_uuid). Every branch is
  kept, since the person typed all of them.
- The export has no model name, no token counts, and no link from a
  conversation to a project, so those fields are declared unsupported.

The other zips (projects, memories, design_chats, claude_code_cloud,
voice_sessions, artifacts, feedback, light_metadata) are not read.
"""
import json
import zipfile
from collections import Counter
from pathlib import Path

from ..common import first_message_hash

SOURCE = "claude_chat"
KIND = "export"
INPUT_NAMES = ("claude_chat",)
FIELDS = {"message_timestamps": True, "tools": True, "models": False, "tokens": False,
          "project": False, "pull_requests": False}


def conversations(folder):
    """Yield every conversation from conversations*.zip or a loose conversations.json."""
    folder = Path(folder)
    for archive in sorted(folder.glob("conversations*.zip")):
        with zipfile.ZipFile(archive) as zf:
            for name in zf.namelist():
                if name.endswith("conversations.json"):
                    with zf.open(name) as handle:
                        yield from json.load(handle)
    loose = folder / "conversations.json"
    if loose.exists():
        yield from json.loads(loose.read_text())


def typed_text(message):
    """The person's own words in a human message, or '' if they typed nothing."""
    blocks = message.get("content") or []
    if any(b.get("type") == "tool_result" for b in blocks):
        return ""
    text = " ".join(b.get("text") or "" for b in blocks if b.get("type") == "text").strip()
    return text or (message.get("text") or "").strip()


def collect(ctx):
    seen = set()
    for convo in conversations(ctx["path"]):
        if convo["uuid"] in seen:
            continue
        seen.add(convo["uuid"])
        stamps, user, tools, first = [], [], Counter(), None
        for msg in sorted(convo.get("chat_messages") or [], key=lambda m: m["created_at"]):
            if msg.get("sender") == "human":
                text = typed_text(msg)
                if text:
                    user.append(msg["created_at"])
                    stamps.append(msg["created_at"])
                    first = first or text
                continue
            stamps.append(msg["created_at"])
            for block in msg.get("content") or []:
                if block.get("stop_timestamp"):
                    stamps.append(block["stop_timestamp"])
                if block.get("type") == "tool_use":
                    tools[block.get("name")] += 1
        if not stamps:
            continue
        stamps.sort()
        yield {
            "session_id": convo["uuid"], "source": SOURCE, "account": ctx["account"], "machine": ctx["machine"],
            "project": None, "project_path": None,
            "start": stamps[0], "end": stamps[-1],
            "message_timestamps": stamps, "user_message_timestamps": sorted(user),
            "user_message_count": len(user),
            "tools": dict(tools), "models": None, "tokens": None, "pull_requests": None,
            "first_message_hash": first_message_hash(first),
        }


def excerpts(ctx, session_ids):
    """Yield the user's own typed messages for the given conversations (insights stage only)."""
    wanted = set(session_ids)
    for convo in conversations(ctx["path"]):
        if convo["uuid"] not in wanted:
            continue
        for msg in sorted(convo.get("chat_messages") or [], key=lambda m: m["created_at"]):
            text = typed_text(msg) if msg.get("sender") == "human" else ""
            if text:
                yield {"session_id": convo["uuid"], "ts": msg["created_at"], "text": text, "title": convo.get("name") or None}
