#!/usr/bin/env python3

"""ChatGPT adapter. Reads a ChatGPT account data export.

Source: input/<account>/chatgpt/, holding the zip from Settings > Data
controls > Export data, left zipped. Structure verified on 2026-12-06:

- The zip root holds conversations-NNN.json files (older exports use one
  conversations.json). Each is a list of conversations with id,
  conversation_id, title, create_time and update_time (epoch seconds),
  default_model_slug, and mapping.
- mapping is a tree: {node_id: {id, parent, message}}. A message has
  author.role ("user" or "assistant" in the verified export), create_time
  (epoch seconds), content {content_type, parts}, and optional metadata
  with model_slug on assistant messages.
- content_type is text, multimodal_text, thoughts or reasoning_recap. A
  user message counts as typed when its parts include non-empty text.
- Regenerated and edited messages are separate branches of the tree.
  Every branch is kept, since the person typed all of them.
- The export has no token counts, no tool-call records, and no project
  link, so those fields are declared unsupported.

The other files (user.json, library_files.json, shared_conversations.json,
attachments and images) are not read.
"""
import json
import re
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from ..common import first_message_hash

SOURCE = "chatgpt"
KIND = "export"
INPUT_NAMES = ("chatgpt",)
FIELDS = {"message_timestamps": True, "tools": False, "models": True, "tokens": False,
          "project": False, "pull_requests": False}

FILES = re.compile(r"(^|/)conversations(-\d+)?\.json$")


def conversations(folder):
    folder = Path(folder)
    for archive in sorted(folder.glob("*.zip")):
        with zipfile.ZipFile(archive) as zf:
            for name in sorted(zf.namelist()):
                if FILES.search(name):
                    with zf.open(name) as handle:
                        yield from json.load(handle)
    for loose in sorted(folder.glob("conversations*.json")):
        yield from json.loads(loose.read_text())


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def messages(convo):
    """Messages in time order as (iso time, role, typed text, model)."""
    out = []
    for node in (convo.get("mapping") or {}).values():
        msg = node.get("message")
        if not msg or not msg.get("create_time"):
            continue
        role = (msg.get("author") or {}).get("role")
        parts = (msg.get("content") or {}).get("parts") or []
        text = " ".join(p for p in parts if isinstance(p, str)).strip()
        out.append((iso(msg["create_time"]), role, text, (msg.get("metadata") or {}).get("model_slug")))
    return sorted(out)


def collect(ctx):
    seen = set()
    for convo in conversations(ctx["path"]):
        cid = convo.get("conversation_id") or convo.get("id")
        if not cid or cid in seen:
            continue
        seen.add(cid)
        stamps, user, models, first = [], [], Counter(), None
        for ts, role, text, model in messages(convo):
            if role == "user":
                if text:
                    user.append(ts)
                    stamps.append(ts)
                    first = first or text
            elif role == "assistant":
                stamps.append(ts)
                if model:
                    models[model] += 1
        if not stamps:
            continue
        yield {
            "session_id": cid, "source": SOURCE, "account": ctx["account"], "machine": ctx["machine"],
            "project": None, "project_path": None,
            "start": stamps[0], "end": stamps[-1],
            "message_timestamps": stamps, "user_message_timestamps": user,
            "user_message_count": len(user),
            "tools": None, "models": dict(models), "tokens": None, "pull_requests": None,
            "first_message_hash": first_message_hash(first),
        }


def excerpts(ctx, session_ids):
    """Yield the user's own typed messages for the given conversations (insights stage only)."""
    wanted = set(session_ids)
    for convo in conversations(ctx["path"]):
        cid = convo.get("conversation_id") or convo.get("id")
        if cid in wanted:
            for ts, role, text, _ in messages(convo):
                if role == "user" and text:
                    yield {"session_id": cid, "ts": ts, "text": text, "title": convo.get("title") or None}
