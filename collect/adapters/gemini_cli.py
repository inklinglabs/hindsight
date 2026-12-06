#!/usr/bin/env python3

"""Gemini CLI adapter. Reads the agy (Antigravity) CLI's local history.

Source: ~/.gemini/antigravity-cli/. Structure verified on 2026-12-05:

- brain/<conversation-id>/.system_generated/logs/transcript.jsonl holds one
  JSON object per step: step_index, source (USER_EXPLICIT, MODEL, SYSTEM),
  type (USER_INPUT, PLANNER_RESPONSE, GENERIC, SYSTEM_MESSAGE,
  ERROR_MESSAGE), status, created_at (UTC), and optionally content,
  tool_calls [{name, args}], input_tokens, cache_read_tokens, output_tokens.
- conversation_summaries.db (SQLite) has one row per conversation with
  workspace_uris, parent_conversation_id and nesting_depth. Rows with
  nesting_depth > 0 are subagents and are folded into nothing: they are
  skipped, since their work belongs to the parent conversation.
- conversations/<id>.db files exist but their tables were empty on the
  machine this was verified on, so they are not read.
- A model name appears on only a few steps, so "models" is declared
  unsupported rather than filled in from partial data.

Most agy conversations are one-shot calls made by another tool, not typed
by the person. Add gemini_cli to skip_sources in config.yaml to leave this
source out. Gemini app (gemini.google.com) history is not stored locally;
that needs a Google Takeout export.
"""
import json
import sqlite3
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlparse

from ..common import first_message_hash, normalize_project

SOURCE = "gemini_cli"
KIND = "local"
FIELDS = {"message_timestamps": True, "tools": True, "models": False, "tokens": True,
          "project": True, "pull_requests": False}


def default_path():
    return Path.home() / ".gemini" / "antigravity-cli"


def summaries(root):
    db = root / "conversation_summaries.db"
    if not db.exists():
        return {}
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute("select conversation_id, workspace_uris, nesting_depth from conversation_summaries").fetchall()
    finally:
        con.close()
    return {cid: (uris, depth) for cid, uris, depth in rows}


def workspace(uris):
    try:
        first = json.loads(uris or "[]")[0]
    except (ValueError, IndexError):
        return None
    path = unquote(urlparse(first).path)
    # Scratch folders created by another tool are not projects.
    return None if path.startswith(("/private/tmp", "/tmp", "/var/folders")) else path


def collect(ctx):
    root = Path(ctx.get("path") or default_path())
    info = summaries(root)
    for log in sorted(root.glob("brain/*/.system_generated/logs/transcript.jsonl")):
        cid = log.parts[-4]
        uris, depth = info.get(cid, (None, 0))
        if depth:
            continue
        stamps, user, tools, tokens, first, has_tokens = [], [], Counter(), Counter(), None, False
        for line in open(log, errors="replace"):
            try:
                step = json.loads(line)
            except json.JSONDecodeError:
                continue
            ts = step.get("created_at")
            if not ts:
                continue
            if step.get("type") == "USER_INPUT" and step.get("source") == "USER_EXPLICIT":
                user.append(ts)
                stamps.append(ts)
                if first is None:
                    first = step.get("content")
            elif step.get("source") == "MODEL":
                stamps.append(ts)
                for call in step.get("tool_calls") or []:
                    tools[call.get("name")] += 1
                if "output_tokens" in step:
                    has_tokens = True
                    tokens["input"] += step.get("input_tokens") or 0
                    tokens["output"] += step.get("output_tokens") or 0
                    tokens["cache_read"] += step.get("cache_read_tokens") or 0
        if not stamps:
            continue
        stamps.sort()
        project, project_path = normalize_project(workspace(uris), ctx["config"].get("project_aliases"))
        yield {
            "session_id": cid, "source": SOURCE, "account": ctx["account"], "machine": ctx["machine"],
            "project": project, "project_path": project_path,
            "start": stamps[0], "end": stamps[-1],
            "message_timestamps": stamps, "user_message_timestamps": sorted(user),
            "user_message_count": len(user),
            "tools": dict(tools), "models": None, "tokens": dict(tokens) if has_tokens else None,
            "pull_requests": None,
            "first_message_hash": first_message_hash(first),
        }


def excerpts(ctx, session_ids):
    """Yield the user's own typed messages for the given sessions (insights stage only)."""
    root = Path(ctx.get("path") or default_path())
    for sid in session_ids:
        log = root / "brain" / sid / ".system_generated" / "logs" / "transcript.jsonl"
        if not log.exists():
            continue
        for line in open(log, errors="replace"):
            step = json.loads(line)
            if step.get("type") == "USER_INPUT" and step.get("source") == "USER_EXPLICIT" and step.get("content"):
                yield {"session_id": sid, "ts": step["created_at"], "text": step["content"], "title": None}
