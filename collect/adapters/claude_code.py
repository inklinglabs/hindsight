#!/usr/bin/env python3

"""Claude Code adapter. Reads local session transcripts, emits normalized records.

Source: ~/.claude/projects/<encoded-cwd>/<session-id>.jsonl, plus subagent
transcripts in <session-id>/subagents/. Structure verified on 2026-12-05
against Claude Code 2.1.197 through 2.1.337:

- One JSON object per line. Conversation records have type "user" or
  "assistant", a "uuid", a "sessionId", a UTC "timestamp" and a "cwd".
- A file can hold records for more than one sessionId, and the same record
  can appear in two files, so records are grouped by sessionId and
  deduplicated by uuid across every file.
- Most "user" records are tool results, not typed prompts. See is_human().
- "pr-link" records (sessionId, prRepository, prNumber, prUrl) mark a pull
  request the session opened or worked on.
- "custom-title" and "ai-title" records carry the session's title.
- One API response is split across several "assistant" records that repeat
  the same message.id and usage block, so tokens are counted once per
  message.id.
"""
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

from ..common import first_message_hash, normalize_project

SOURCE = "claude_code"
KIND = "local"  # reads this machine's own data, not an export in input/
FIELDS = {"message_timestamps": True, "tools": True, "models": True, "tokens": True, "project": True,
          "pull_requests": True}

NOT_TYPED = ("<local-command-stdout>", "<task-notification>", "[Request interrupted", "<command-message>", "<system-reminder>")


def default_path():
    base = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(base) / "projects"


def user_text(record):
    """Text of a user record, or None if it carries a tool result."""
    content = record.get("message", {}).get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return None
    if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
        return None
    return " ".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")


def is_human(record, text):
    """True only for a prompt the person typed (or a slash command they ran)."""
    if text is None or not text.strip():
        return False
    if any(record.get(k) for k in ("isMeta", "isCompactSummary", "toolUseResult", "isSidechain", "agentId")):
        return False
    origin = (record.get("origin") or {}).get("kind")
    if origin not in (None, "human"):
        return False
    return not text.lstrip().startswith(NOT_TYPED)


def collect(ctx):
    root = Path(ctx.get("path") or default_path())
    aliases = ctx["config"].get("project_aliases")
    sessions = defaultdict(lambda: {
        "all": [], "user": [], "tools": Counter(), "models": Counter(),
        "cwds": Counter(), "usage": {}, "first": None, "prs": set(),
    })
    seen = set()
    for file in sorted(root.glob("**/*.jsonl")):
        with open(file, errors="replace") as handle:
            for line in handle:
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                kind, sid, ts, uuid = rec.get("type"), rec.get("sessionId"), rec.get("timestamp"), rec.get("uuid")
                if kind == "pr-link" and sid and rec.get("prRepository"):
                    sessions[sid]["prs"].add(f'{rec["prRepository"]}#{rec.get("prNumber")}')
                    continue
                if kind not in ("user", "assistant") or not sid or not ts or uuid in seen:
                    continue
                seen.add(uuid)
                s = sessions[sid]
                if rec.get("cwd") and not rec.get("agentId"):
                    s["cwds"][rec["cwd"]] += 1
                if kind == "user":
                    text = user_text(rec)
                    if is_human(rec, text):
                        s["user"].append(ts)
                        s["all"].append(ts)
                        if s["first"] is None or ts < s["first"][0]:
                            s["first"] = (ts, text)
                    continue
                msg = rec.get("message", {})
                model = msg.get("model")
                if model == "<synthetic>":
                    continue
                s["all"].append(ts)
                for block in msg.get("content") or []:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        s["tools"][block.get("name")] += 1
                mid = msg.get("id") or uuid
                if mid not in s["usage"]:
                    s["models"][model] += 1
                if msg.get("usage"):
                    s["usage"][mid] = msg["usage"]

    for sid, s in sessions.items():
        if not s["all"]:
            continue
        stamps = sorted(s["all"])
        cwd = s["cwds"].most_common(1)[0][0] if s["cwds"] else None
        project, project_path = normalize_project(cwd, aliases)
        tokens = Counter()
        for usage in s["usage"].values():
            tokens["input"] += usage.get("input_tokens") or 0
            tokens["output"] += usage.get("output_tokens") or 0
            tokens["cache_read"] += usage.get("cache_read_input_tokens") or 0
            tokens["cache_creation"] += usage.get("cache_creation_input_tokens") or 0
        yield {
            "session_id": sid,
            "source": SOURCE,
            "account": ctx["account"],
            "machine": ctx["machine"],
            "project": project,
            "project_path": project_path,
            "start": stamps[0],
            "end": stamps[-1],
            "message_timestamps": stamps,
            "user_message_timestamps": sorted(s["user"]),
            "user_message_count": len(s["user"]),
            "tools": dict(s["tools"]),
            "models": dict(s["models"]),
            "tokens": dict(tokens) if s["usage"] else None,
            "pull_requests": sorted(s["prs"]),
            "first_message_hash": first_message_hash(s["first"][1]) if s["first"] else None,
        }


def excerpts(ctx, session_ids):
    """Yield the user's own typed messages for the given sessions (insights stage only)."""
    wanted, root, seen, titles, out = set(session_ids), Path(ctx.get("path") or default_path()), set(), {}, []
    for file in sorted(root.glob("*/*.jsonl")):
        with open(file, errors="replace") as handle:
            for line in handle:
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                sid = rec.get("sessionId")
                if sid not in wanted:
                    continue
                if rec.get("type") in ("custom-title", "ai-title"):
                    titles[sid] = rec.get("customTitle") or rec.get("aiTitle") or titles.get(sid)
                elif rec.get("type") == "user" and rec.get("uuid") not in seen:
                    seen.add(rec.get("uuid"))
                    text = user_text(rec)
                    if is_human(rec, text) and not text.lstrip().startswith("<"):
                        out.append({"session_id": sid, "ts": rec["timestamp"], "text": text})
    for item in sorted(out, key=lambda x: x["ts"]):
        yield {**item, "title": titles.get(item["session_id"])}
