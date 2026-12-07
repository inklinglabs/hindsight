#!/usr/bin/env python3

"""Stage 1b: merge collected records from every machine and account into stats.json.

Applies the counting rules in METHODOLOGY.md. Deterministic, no model calls.
Share mode is the default: accounts not marked share: true are left out
entirely. --private includes everything and marks the output as private.
"""
import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from .common import COLLECTED, FIELD_NAMES, ROOT, load_config, parse_ts

GAP_LIMIT = 300  # seconds; longer gaps are idle time
LATE_START, LATE_END = 22, 5  # 22:00 through 04:59 local
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def active_seconds(stamps):
    """Sum of gaps between consecutive messages, counting only gaps under 5 minutes."""
    total = 0.0
    for a, b in zip(stamps, stamps[1:]):
        gap = (b - a).total_seconds()
        if gap < GAP_LIMIT:
            total += gap
    return total


def longest_streak(days):
    best, run, start, prev, best_span = 0, 0, None, None, (None, None)
    for day in sorted(days):
        if prev is not None and day - prev == timedelta(days=1):
            run += 1
        else:
            run, start = 1, day
        if run > best:
            best, best_span = run, (start, day)
        prev = day
    return best, best_span


def is_late(dt):
    return dt.hour >= LATE_START or dt.hour < LATE_END


def tool_label(name):
    if name and name.startswith("mcp__"):
        server = name.split("__")[1].replace("claude_ai_", "").replace("_", " ")
        if re.fullmatch(r"[0-9a-f-]{32,36}", server):
            server = "Unnamed connector"
        return f"{server} (MCP)"
    return name


def load_records():
    sources_meta, records = [], []
    for file in sorted(COLLECTED.glob("*/*.jsonl")):
        with open(file) as handle:
            for line in handle:
                row = json.loads(line)
                if "_meta" in row:
                    sources_meta.append(row["_meta"])
                else:
                    records.append(row)
    return sources_meta, records


def dedupe(records):
    """Match on session id, then on start minute plus first-message hash. Keep the fuller copy."""
    kept, by_id, by_fp, dropped = [], {}, {}, 0
    for rec in sorted(records, key=lambda r: -len(r["message_timestamps"] or [])):
        fp = (rec["start"][:16], rec["first_message_hash"]) if rec["first_message_hash"] else None
        if rec["session_id"] in by_id or (fp and fp in by_fp):
            dropped += 1
            continue
        by_id[rec["session_id"]] = rec
        if fp:
            by_fp[fp] = rec
        kept.append(rec)
    return kept, dropped


def eligible(cfg, private):
    """Apply share flags, dedupe, the window and the 2-message rule. Shared with the insights stage."""
    tz = ZoneInfo(cfg["timezone"])
    win_start = datetime.combine(cfg["window"]["start"], time.min, tz)
    win_end = datetime.combine(cfg["window"]["end"] + timedelta(days=1), time.min, tz)
    shared = {name for name, a in cfg["accounts"].items() if (a or {}).get("share") is True}

    meta, records = load_records()
    skip = set(cfg["skip_sources"])
    meta = [m for m in meta if m["source"] not in skip]
    records = [r for r in records if r["source"] not in skip]
    excluded = Counter()
    if not private:
        before = len(records)
        records = [r for r in records if r["account"] in shared]
        excluded["sessions_in_unshared_accounts"] = before - len(records)
    records, excluded["duplicates"] = dedupe(records)
    aliases = cfg["project_aliases"]
    records = [{**r, "project": aliases.get(r["project"], r["project"])} for r in records]

    sessions = []
    for rec in records:
        start = parse_ts(rec["start"]).astimezone(tz)
        if not (win_start <= start < win_end):
            excluded["outside_window"] += 1
            continue
        if rec["user_message_count"] < 2:
            excluded["under_2_user_messages"] += 1
            continue
        clip = lambda xs: [d for d in (parse_ts(x).astimezone(tz) for x in xs or []) if win_start <= d < win_end]
        sessions.append({**rec, "_start": start, "_all": clip(rec["message_timestamps"]),
                         "_user": clip(rec["user_message_timestamps"])})
    return meta, sessions, excluded


def build(cfg, private):
    tz = ZoneInfo(cfg["timezone"])
    allow = set(cfg["allowlist_projects"])
    meta, sessions, excluded = eligible(cfg, private)

    fields = defaultdict(dict)
    for m in meta:
        fields[m["source"]] = m["fields"]

    weekday, month, weekday_active, month_active = Counter(), Counter(), Counter(), Counter()
    projects, project_sessions, tools, models, tokens = Counter(), Counter(), Counter(), Counter(), Counter()
    by_source = defaultdict(lambda: {"sessions": 0, "active_seconds": 0.0, "accounts": set(), "machines": set(),
                                     "first": None, "last": None})
    days, user_total, late, total_active = set(), 0, 0, 0.0
    prs, pr_projects, by_hour = set(), set(), [0] * 24
    real_projects, source_month = set(), defaultdict(Counter)
    for s in sessions:
        act = active_seconds(s["_all"])
        total_active += act
        wd, mo = WEEKDAYS[s["_start"].weekday()], s["_start"].strftime("%Y-%m")
        source_month[mo][s["source"]] += 1
        if s["project"]:
            real_projects.add(s["project"])
        weekday[wd] += 1
        month[mo] += 1
        weekday_active[wd] += act
        month_active[mo] += act
        # Sessions with no project (sources that cannot supply one) stay out of the project ranking.
        if s["project"]:
            name = s["project"] if private or s["project"] in allow else "Other projects"
            projects[name] += act
            project_sessions[name] += 1
        for tool, n in (s["tools"] or {}).items():
            tools[tool_label(tool)] += n
        for model, n in (s["models"] or {}).items():
            models[model] += n
        for key, n in (s["tokens"] or {}).items():
            tokens[key] += n
        for pr in s.get("pull_requests") or []:
            prs.add(pr)
            pr_projects.add(pr.split("#")[0])
        for d in s["_user"]:
            days.add(d.date())
            user_total += 1
            late += is_late(d)
            by_hour[d.hour] += 1
        src = by_source[s["source"]]
        src["sessions"] += 1
        src["active_seconds"] += act
        src["accounts"].add(s["account"])
        src["machines"].add(s["machine"])
        day = s["_start"].date().isoformat()
        src["first"] = min(src["first"] or day, day)
        last = (s["_all"][-1] if s["_all"] else s["_start"]).date().isoformat()
        src["last"] = max(src["last"] or last, last)

    streak, span = longest_streak(days)
    n = len(sessions) or 1
    persona_scores = {
        "shipper": len(prs) / 40,
        "regular": streak / 21,
        "night_shift": (late / user_total if user_total else 0) / 0.25,
        "weekender": ((weekday["Saturday"] + weekday["Sunday"]) / n) / 0.35,
        "mixologist": sum(1 for v in by_source.values() if v["sessions"] / n >= 0.10) / 3,
        "deep_diver": (total_active / 60 / n) / 45,
    }
    best = max(persona_scores, key=persona_scores.get) if sessions else None
    persona = best if best and persona_scores[best] >= 1 else "explorer"
    rank = lambda c, extra: sorted(c, key=lambda k: (-c[k], -extra[k]))[0] if c else None
    accounts = sorted({s["account"] for s in sessions})
    return {
        "generated_at": datetime.now(tz).isoformat(timespec="seconds"),
        "mode": "private" if private else "share",
        "window": {"start": cfg["window"]["start"].isoformat(), "end": cfg["window"]["end"].isoformat()},
        "timezone": cfg["timezone"],
        "coverage": {
            "accounts": len(accounts),
            "tools": len(by_source),
            "shared_accounts_only": not private,
            "sources": {
                name: {"sessions": v["sessions"], "active_seconds": round(v["active_seconds"]),
                       "share_of_sessions": round(v["sessions"] / len(sessions), 4),
                       "share_of_active_time": round(v["active_seconds"] / total_active, 4) if total_active else None,
                       "accounts": len(v["accounts"]), "machines": len(v["machines"]),
                       "first_session": v["first"], "last_activity": v["last"],
                       "fields": {f: bool(fields[name].get(f)) for f in FIELD_NAMES}}
                for name, v in sorted(by_source.items())
            },
        },
        "totals": {
            "sessions": len(sessions),
            "active_seconds": round(total_active),
            "active_hours": round(total_active / 3600, 1),
            "user_messages": user_total,
            "active_days": len(days),
            "projects": len(real_projects),
            "weekend_sessions": weekday["Saturday"] + weekday["Sunday"],
        },
        "persona": {"id": persona, "scores": {k: round(v, 3) for k, v in persona_scores.items()}},
        "source_by_month": {m: dict(c) for m, c in sorted(source_month.items())},
        "by_weekday": {d: {"sessions": weekday[d], "active_seconds": round(weekday_active[d])} for d in WEEKDAYS},
        "by_month": {m: {"sessions": month[m], "active_seconds": round(month_active[m])} for m in sorted(month)},
        "busiest_weekday": rank(weekday, weekday_active),
        "busiest_month": rank(month, month_active),
        "longest_streak": {"days": streak, "start": span[0].isoformat() if span[0] else None,
                           "end": span[1].isoformat() if span[1] else None},
        "top_projects": [{"project": p, "active_seconds": round(a), "sessions": project_sessions[p]}
                         for p, a in projects.most_common()],
        "top_tools": [{"tool": t, "calls": n} for t, n in tools.most_common(15)],
        "models": dict(models.most_common()),
        "tokens": dict(tokens) or None,
        "shipped": {"pull_requests": len(prs), "repositories": len(pr_projects)},
        "by_hour": by_hour,
        "active_dates": sorted(d.isoformat() for d in days),
        "late_night": {"user_messages": late, "all_user_messages": user_total,
                       "share": round(late / user_total, 4) if user_total else None},
        "excluded": dict(excluded),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private", action="store_true", help="include every account and lift the allowlist")
    args = parser.parse_args()
    stats = build(load_config(), args.private)
    (ROOT / "stats.json").write_text(json.dumps(stats, indent=2) + "\n")
    t = stats["totals"]
    print(f'stats.json ({stats["mode"]} mode): {t["sessions"]} sessions, {t["active_hours"]} active hours, '
          f'{stats["coverage"]["accounts"]} accounts, {stats["coverage"]["tools"]} tools')
    if not args.private and not t["sessions"]:
        print("No sessions in share mode. Mark an account share: true in config.yaml, or use --private.")


if __name__ == "__main__":
    main()
