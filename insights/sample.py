#!/usr/bin/env python3

"""Stage 2a: build the one file the insights model is allowed to read.

Writes insights_input.json. That file is the complete list of content that
leaves this machine for the model: a sample of your own typed messages and
session titles, from sessions that pass every rule below.

- Share mode (default): only accounts marked share: true, and within them
  only projects on allowlist_projects. Chats with no project are left out
  unless the account sets insights_include_unprojected: true.
- --private: every account and project.
- Always: projects in exclude_projects are dropped, any project,
  title or message that touches health, family, finances, faith or HR is
  dropped, and any message that looks like it holds a credential is dropped.
"""
import argparse
import json
from collections import defaultdict
from datetime import datetime

from collect.adapters import ADAPTERS
from collect.common import INPUT, ROOT, hostname, load_config
from collect.merge import active_seconds, eligible

from .rules import has_secret, is_sensitive

MAX_CHARS = 400


def pick_messages(messages, limit):
    """First two messages plus an even spread of the rest."""
    if len(messages) <= limit:
        return messages
    head, rest = messages[:2], messages[2:]
    step = len(rest) / (limit - 2)
    return head + [rest[int(i * step)] for i in range(limit - 2)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private", action="store_true")
    parser.add_argument("--max-sessions", type=int, default=40)
    parser.add_argument("--max-messages", type=int, default=8, help="per session")
    args = parser.parse_args()
    cfg = load_config()
    allow, deny = set(cfg["allowlist_projects"]), set(cfg["exclude_projects"])
    _, sessions, _ = eligible(cfg, args.private)

    skipped = defaultdict(int)
    pool = []
    for s in sessions:
        name = s["project"]
        unprojected_ok = name is None and (cfg["accounts"].get(s["account"]) or {}).get("insights_include_unprojected") is True
        if not args.private and name not in allow and not unprojected_ok:
            skipped["project not on allowlist"] += 1
        elif name in deny or is_sensitive((name or "").replace("-", " ").replace("_", " ")):
            skipped["excluded or sensitive project"] += 1
        else:
            pool.append({**s, "_active": active_seconds(s["_all"])})

    # Spread the sample across months, longest sessions first within each.
    by_month = defaultdict(list)
    for s in pool:
        by_month[s["_start"].strftime("%Y-%m")].append(s)
    per_month = max(1, -(-args.max_sessions // max(len(by_month), 1)))
    chosen = []
    for month in sorted(by_month):
        chosen += sorted(by_month[month], key=lambda s: -s["_active"])[:per_month]
    chosen = {s["session_id"]: s for s in chosen[:args.max_sessions]}
    # Keep every session an existing card cites, so its sources stay checkable.
    review_file, cards_file = ROOT / "review.json", ROOT / "cards.json"
    if review_file.exists() and cards_file.exists():
        live = {c["id"] for c in json.loads(cards_file.read_text())["cards"] if c.get("status") != "dropped"}
        cited = {sid for cid, r in json.loads(review_file.read_text()).items() if cid in live for sid in r["session_ids"]}
        chosen.update({s["session_id"]: s for s in pool if s["session_id"] in cited})

    machine = (cfg["machines"].get(hostname()) or {}).get("name")
    texts = defaultdict(list)
    titles, raw_titles, flagged = {}, set(), set()
    by_source = defaultdict(list)
    for s in chosen.values():
        by_source[s["source"]].append(s)
    for source, group in by_source.items():
        adapter = ADAPTERS[source]
        if not hasattr(adapter, "excerpts"):
            continue
        local = [s["session_id"] for s in group if s["machine"] == machine]
        calls = [({"config": cfg}, local)] if adapter.KIND == "local" else [
            ({"config": cfg, "path": INPUT / acct / adapter.INPUT_NAMES[0]}, [s["session_id"] for s in group if s["account"] == acct])
            for acct in {s["account"] for s in group}]
        for ctx, ids in calls:
            for item in adapter.excerpts(ctx, ids):
                if item.get("title"):
                    raw_titles.add(item["session_id"])
                    if not is_sensitive(item["title"]):
                        titles[item["session_id"]] = item["title"]
                if has_secret(item["text"]):
                    skipped["message containing a credential"] += 1
                    continue
                if is_sensitive(item["text"]):
                    flagged.add(item["session_id"])
                    skipped["sensitive message"] += 1
                    continue
                texts[item["session_id"]].append({"ts": item["ts"], "text": " ".join(item["text"].split())[:MAX_CHARS]})

    # A chat with no project has no allowlist behind it, so one sensitive
    # title or message drops the whole conversation, not just that message.
    tainted = set()
    for sid, s in chosen.items():
        if s["project"] is None and (sid in flagged or (sid in raw_titles and sid not in titles)):
            tainted.add(sid)
    out_sessions = []
    for sid, s in chosen.items():
        if sid in tainted:
            skipped["project-less chat touching a sensitive topic"] += 1
            continue
        if not texts[sid]:
            skipped["no readable messages on this machine"] += 1
            continue
        out_sessions.append({
            "session_id": sid, "source": s["source"], "account": s["account"], "project": s["project"],
            "date": s["_start"].date().isoformat(), "title": titles.get(sid),
            "active_minutes": round(s["_active"] / 60), "pull_requests": len(s.get("pull_requests") or []),
            "messages": pick_messages(texts[sid], args.max_messages),
        })
    out_sessions.sort(key=lambda x: x["date"])
    payload = {
        "mode": "private" if args.private else "share",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "note": "Messages are the user's own typed words, cut to 400 characters. Nothing else is sent.",
        "sessions": out_sessions,
    }
    (ROOT / "insights_input.json").write_text(json.dumps(payload, indent=1) + "\n")
    chars = sum(len(m["text"]) for s in out_sessions for m in s["messages"])
    print(f'insights_input.json ({payload["mode"]} mode): {len(out_sessions)} sessions, '
          f'{sum(len(s["messages"]) for s in out_sessions)} messages, {chars:,} characters')
    for reason, n in skipped.items():
        print(f"  left out: {n} ({reason})")
    if not out_sessions and not args.private:
        print("Nothing is eligible. Add projects to allowlist_projects and mark an account share: true.")


if __name__ == "__main__":
    main()
