#!/usr/bin/env python3

"""Gemini app adapter. Reads a Google Takeout export of Gemini Apps activity.

Source: input/<account>/google_takeout/ (or gemini/), holding the Takeout
zip, left zipped. In Takeout choose "My Activity", limit it to "Gemini
Apps", and set the format to JSON. The "Gemini" product in Takeout holds
only Gems and scheduled actions, not chats. Structure verified on
2026-12-05:

- Takeout/My Activity/Gemini Apps/MyActivity.json is a flat list with one
  record per action: {header, title, time (UTC), products, activityControls,
  details: [{name, url}], safeHtmlItem: [{html}], subtitles, attachedFiles,
  imageFile}.
- A prompt has a title starting with "Prompted " followed by what the
  person typed. Other titles ("Cleared ...", "Created ...") are not prompts.
- There is no conversation object. A prompt's details hold a
  https://gemini.google.com/app/<id> link, and that id is used as the
  session id. Prompts with no such link cannot be tied to a conversation
  and are skipped.
- Only the prompt time is recorded, not when the reply finished, so
  message timestamps are the person's prompts only. Model, tokens, tools
  and project are not in the export and are declared unsupported.
"""
import json
import re
import zipfile
from collections import defaultdict
from pathlib import Path

from ..common import first_message_hash

SOURCE = "gemini"
KIND = "export"
INPUT_NAMES = ("google_takeout", "gemini", "gemini_google_takeout")
FIELDS = {"message_timestamps": True, "tools": False, "models": False, "tokens": False,
          "project": False, "pull_requests": False}

PREFIX = "Prompted "
CONVO = re.compile(r"https://gemini\.google\.com/app/([A-Za-z0-9_-]+)")


def activity(folder):
    folder = Path(folder)
    for archive in sorted(folder.glob("*.zip")):
        with zipfile.ZipFile(archive) as zf:
            for name in zf.namelist():
                if name.endswith("Gemini Apps/MyActivity.json"):
                    with zf.open(name) as handle:
                        yield from json.load(handle)
    for loose in folder.glob("**/Gemini Apps/MyActivity.json"):
        yield from json.loads(loose.read_text())


def prompts(folder):
    """Group typed prompts by conversation id: {id: [(time, text), ...]}."""
    groups, seen = defaultdict(list), set()
    for rec in activity(folder):
        title = rec.get("title") or ""
        if not title.startswith(PREFIX) or not rec.get("time"):
            continue
        ids = [m.group(1) for d in rec.get("details") or [] for m in [CONVO.search(d.get("url") or "")] if m]
        if not ids or (ids[0], rec["time"]) in seen:
            continue
        seen.add((ids[0], rec["time"]))
        groups[ids[0]].append((rec["time"], title[len(PREFIX):]))
    return {cid: sorted(items) for cid, items in groups.items()}


def collect(ctx):
    for cid, items in prompts(ctx["path"]).items():
        stamps = [t for t, _ in items]
        yield {
            "session_id": f"gemini-{cid}", "source": SOURCE, "account": ctx["account"], "machine": ctx["machine"],
            "project": None, "project_path": None,
            "start": stamps[0], "end": stamps[-1],
            "message_timestamps": stamps, "user_message_timestamps": stamps,
            "user_message_count": len(stamps),
            "tools": None, "models": None, "tokens": None, "pull_requests": None,
            "first_message_hash": first_message_hash(items[0][1]),
        }


def excerpts(ctx, session_ids):
    """Yield the user's own typed prompts for the given conversations (insights stage only)."""
    wanted = set(session_ids)
    for cid, items in prompts(ctx["path"]).items():
        if f"gemini-{cid}" in wanted:
            for ts, text in items:
                yield {"session_id": f"gemini-{cid}", "ts": ts, "text": text, "title": None}
