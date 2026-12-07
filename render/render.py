#!/usr/bin/env python3

"""Stage 3: turn stats.json and approved cards into 1080x1080 PNG cards and a PDF.

Every number on a card comes from a named field in stats.json; the fields
each card used are written to cards-manifest.json beside the images. The
playful lines on numbers cards are fixed templates chosen by those same
fields, never model-written. A card is skipped when no source supplies its
fields. coverage.md and a copy of METHODOLOGY.md are written beside the
images. Private-mode output is always watermarked.
"""
import argparse
import html
import json
import tempfile
from datetime import date, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
THEMES = Path(__file__).resolve().parent / "themes"
FONTS = Path(__file__).resolve().parent / "fonts"

# Each card gets a color field: (background, ink, accent). Accent is only used for shapes and dots.
THEME_COLORS = {
    "day": [("#ffd23f", "#111111", "#ff4d6d"), ("#ff6b5e", "#111111", "#ffd23f"), ("#3d5afe", "#ffffff", "#2ee6a6"),
            ("#2ee6a6", "#111111", "#3d5afe"), ("#ff8fd6", "#111111", "#3d5afe"), ("#b9a1ff", "#111111", "#ffd23f"),
            ("#111111", "#ffffff", "#ff4d6d")],
    "night": [("#141b5e", "#ffffff", "#ffd23f"), ("#4a0f57", "#ffffff", "#ff8fd6"), ("#0b4634", "#ffffff", "#2ee6a6"),
              ("#6b1220", "#ffffff", "#ffb020"), ("#0d0d0f", "#ffffff", "#c8ff2e"), ("#0f3d66", "#ffffff", "#39d0ff"),
              ("#3a2a00", "#ffffff", "#ffd23f")],
}
# The AI mix card needs four distinguishable series colors, so it sits on a neutral field.
NEUTRAL = {"day": ("#f4f1ea", "#111111", "#ff4d6d", ["#2f6bff", "#ff5a36", "#19b37a", "#eda100"]),
           "night": ("#0d0d0f", "#ffffff", "#c8ff2e", ["#3987e5", "#d95926", "#199e70", "#c98500"])}
SHAPES = ['<i class="sh c1"></i>', '<i class="sh r1"></i>', '<i class="sh p1"></i><i class="sh p1b"></i>',
          '<i class="sh q1"></i>', '<i class="sh c2"></i><i class="sh c2b"></i>', '<i class="sh s1"></i>']
SOURCE_NAMES = {"claude_code": "Claude Code", "claude_chat": "Claude", "chatgpt": "ChatGPT",
                "gemini": "Gemini", "gemini_cli": "Gemini CLI"}
KICKERS = {"catchphrase": "on repeat", "promotion": "your new job title", "weirdly_good_at": "secret talent",
           "signature_move": "classic you", "smallest_hill": "the hill you'll die on"}
# Deterministic personas. The id is chosen in collect/merge.py from stats; see METHODOLOGY.md.
PERSONAS = {
    "shipper": ("The Shipper", "Ideas go in. Pull requests come out."),
    "regular": ("The Regular", "Same time tomorrow? You never even had to ask."),
    "night_shift": ("The Night Shift", "Your best ideas clock in after 10 pm."),
    "weekender": ("The Weekender", "Saturday is a workday when the project is fun enough."),
    "mixologist": ("The Mixologist", "Why pick one AI when you can pour a few?"),
    "deep_diver": ("The Deep Diver", "You don't pop in. You move in."),
    "explorer": ("The Explorer", "A new project every time someone looks away."),
}


def esc(value):
    return html.escape(str(value))


def nice_date(iso, year=False):
    d = date.fromisoformat(iso)
    return f"{d.strftime('%b')} {d.day}" + (f", {d.year}" if year else "")


def hours(seconds):
    h = seconds / 3600
    return f"{h:.1f} hours" if h < 10 else f"{round(h):,} hours"


def plural(n, word):
    return f"{n:,} {word}" if n == 1 else f"{n:,} {word}s"


def supports(stats, field):
    """True when at least one source in the recap supplies this field."""
    return any(s["fields"].get(field) for s in stats["coverage"]["sources"].values())


def fit(text, width=900, ratio=0.6, cap=10_000):
    """Largest font size (px) at which text fits the card width on one line."""
    return min(cap, int(width / (max(len(text), 1) * ratio)))


def headline_size(text):
    n = len(text)
    return 124 if n <= 20 else 104 if n <= 34 else 88 if n <= 50 else 72 if n <= 70 else 60


def kick(text):
    return f'<div class="kick">{esc(text)}</div>'


def months_in_window(stats):
    start, end = date.fromisoformat(stats["window"]["start"]), date.fromisoformat(stats["window"]["end"])
    out, d = [], start.replace(day=1)
    while d <= end:
        out.append(d)
        d = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    return out


def columns(values, labels, hi, height=220):
    top = max(values) or 1
    bars = "".join(f'<div class="{"hi" if i == hi else ""}" style="height:{v / top * 100:.1f}%"></div>' for i, v in enumerate(values))
    axis = "".join(f'<span class="{"hi" if i == hi else ""}">{esc(l)}</span>' for i, l in enumerate(labels))
    return f'<div class="cols" style="--h:{height}px">{bars}</div><div class="axis">{axis}</div>'


def ranked(rows):
    """rows: [(name, value, label)] already in rank order."""
    top = max(v for _, v, _ in rows) or 1
    out = ['<div class="rank">']
    for i, (name, value, label) in enumerate(rows, 1):
        kind = " other" if name == "Everything else" else " top" if i == 1 else ""
        num = "" if kind == " other" else f"{i}"
        out.append(f'<div class="row{kind}"><span class="n">{num}</span><span class="name">{esc(name)}</span>'
                   f'<span class="val">{esc(label)}</span><div class="track"><div class="fill" style="width:{min(value / top, 1) * 100:.1f}%"></div></div></div>')
    return "".join(out) + "</div>"


# ---- numbers cards -------------------------------------------------------

def card_title(stats, name):
    """Cover card: the year, big, with the owner's name."""
    year = stats["window"]["end"][:4]
    start, end = stats["window"]["start"], stats["window"]["end"]
    tools = [SOURCE_NAMES.get(k, k) for k in stats["coverage"]["sources"]]
    who = f"{esc(name)}&#39;s year with AI" if name else "My year with AI"
    body = ('<i class="sh t-ring"></i><i class="sh t-dot"></i><i class="sh t-pill"></i><i class="sh t-pill2"></i><i class="sh t-half"></i>'
            '<div class="t-word">hindsight</div>'
            f'<div class="t-year"><span>{esc(year[:2])}</span><span>{esc(year[2:])}</span></div>'
            f'<div class="t-who">{who},<br>rewound.</div>'
            f'<div class="t-meta"><span>{nice_date(start)} to {nice_date(end)}</span><span>{esc(" + ".join(tools))}</span></div>')
    return {"id": "title", "html": body, "fields": ["window", "coverage.sources"], "bare": True}


def card_open(stats, name):
    t, cov = stats["totals"], stats["coverage"]
    big = f"{t['sessions']:,}"
    scope = f'{plural(cov["accounts"], "shared account" if cov["shared_accounts_only"] else "account")}, {plural(cov["tools"], "tool")}'
    body = (kick("the big number") + f'<div class="big" style="--fit:{fit(big, 760)}px">{big}</div>'
            '<div class="unit">conversations with a computer. Let&#39;s rewind.</div>'
            f'<div class="zing">That is every session with at least two messages from you, across {esc(scope)}.</div>'
            '<div class="grow"></div>')
    return {"id": "open", "html": body, "fields": ["totals.sessions", "coverage.accounts", "coverage.tools"]}


def card_time(stats):
    t = stats["totals"]
    months = months_in_window(stats)
    secs = [stats["by_month"].get(m.strftime("%Y-%m"), {}).get("active_seconds", 0) for m in months]
    hi = max(range(len(secs)), key=lambda i: secs[i])
    hrs = t["active_seconds"] / 3600
    big = f"{round(hrs):,}"
    workdays = round(hrs / 8)
    body = (kick("time well spent") + f'<div class="big" style="--fit:{fit(big, 700)}px">{big}</div>'
            '<div class="unit">hours of real back-and-forth.</div>'
            f'<div class="zing">That is {plural(workdays, "eight-hour workday")}, idle time not included. '
            f'{months[hi].strftime("%B")} went the hardest.</div>'
            + columns(secs, [m.strftime("%b") for m in months], hi))
    return {"id": "time", "html": body, "fields": ["totals.active_seconds", "by_month[].active_seconds"]}


def card_weekday(stats):
    days = list(stats["by_weekday"].items())
    counts = [v["sessions"] for _, v in days]
    hi = max(range(7), key=lambda i: (counts[i], days[i][1]["active_seconds"]))
    lo = min(range(7), key=lambda i: counts[i])
    busiest = days[hi][0]
    body = (kick("your power day") + f'<div class="big" style="--fit:{fit(busiest + "s", 700)}px">{esc(busiest)}s</div>'
            f'<div class="unit">{counts[hi]:,} sessions kicked off on a {esc(busiest)}.</div>'
            f'<div class="zing">{esc(days[lo][0])} got the least of you, with {counts[lo]:,}.</div>'
            + columns(counts, [d[:3] for d, _ in days], hi, 200))
    return {"id": "weekday", "html": body, "fields": ["by_weekday[].sessions", "busiest_weekday"]}


def card_streak(stats):
    streak, t = stats["longest_streak"], stats["totals"]
    if not streak["days"] or "active_dates" not in stats:
        return None
    active = set(stats["active_dates"])
    run_start, run_end = streak["start"], streak["end"]
    start, end = date.fromisoformat(stats["window"]["start"]), date.fromisoformat(stats["window"]["end"])
    d = start - timedelta(days=(start.weekday() + 1) % 7)
    dots = []
    while d <= end or d.weekday() != 6:
        iso = d.isoformat()
        cls = "off" if d < start or d > end else "run" if run_start <= iso <= run_end else "on" if iso in active else ""
        dots.append(f'<i class="{cls}"></i>')
        d += timedelta(days=1)
    big = str(streak["days"])
    total_days = (end - start).days + 1
    zing = "Not one day off." if streak["days"] >= 14 else "A solid run."
    body = (kick("the streak") + f'<div class="big" style="--fit:{fit(big, 600)}px">{big}</div>'
            f'<div class="unit">days in a row, {nice_date(run_start)} to {nice_date(run_end)}.</div>'
            f'<div class="zing">{zing} You showed up on {t["active_days"]:,} of {total_days:,} days this year.</div>'
            f'<div class="heat">{"".join(dots)}</div>'
            '<div class="legend"><span><i style="background:var(--ink)"></i>the streak</span>'
            '<span><i style="background:var(--mid)"></i>showed up</span><span><i style="background:var(--faint)"></i>day off</span>'
            '<span>one column per week</span></div>')
    return {"id": "streak", "html": body,
            "fields": ["longest_streak.days", "longest_streak.start", "longest_streak.end", "active_dates", "totals.active_days"]}


def card_late(stats):
    late = stats["late_night"]
    if late["share"] is None or "by_hour" not in stats:
        return None
    by_hour = stats["by_hour"]
    top = max(by_hour) or 1
    bars = "".join(f'<div class="{"hi" if h >= 22 or h < 5 else ""}" style="height:{n / top * 100:.1f}%"></div>'
                   for h, n in enumerate(by_hour))
    labels = {0: "12a", 6: "6a", 12: "12p", 18: "6p"}
    axis = "".join(f"<span>{labels.get(h, '')}</span>" for h in range(24))
    share = late["share"]
    big = f"{round(share * 100)}%"
    zing = ("You mostly kept office hours." if share < 0.10 else "The night shift knows your name." if share < 0.25
            else "Sleep is a suggestion, apparently.")
    body = (kick("after dark") + f'<div class="big" style="--fit:{fit(big, 640)}px">{big}</div>'
            '<div class="unit">of your messages landed between 10 pm and 5 am.</div>'
            f'<div class="zing">{zing} That is {late["user_messages"]:,} of {late["all_user_messages"]:,} messages.</div>'
            f'<div class="cols" style="--h:200px">{bars}</div><div class="axis" style="text-transform:none">{axis}</div>')
    return {"id": "late-night", "html": body,
            "fields": ["late_night.share", "late_night.user_messages", "late_night.all_user_messages", "by_hour"]}


def card_mix(stats):
    sources = stats["coverage"]["sources"]
    if not 2 <= len(sources) <= 4:
        return None
    order = sorted(sources.items(), key=lambda kv: -kv[1]["sessions"])
    name = lambda key: SOURCE_NAMES.get(key, key)

    def bar(caption, field):
        segs = []
        for i, (key, v) in enumerate(order):
            share = (v[field] or 0) * 100
            segs.append(f'<div style="width:{share:.2f}%;background:var(--s{i});color:var(--t{i},#fff)">{f"{round(share)}%" if share >= 9 else ""}</div>')
        return f'<div class="stack"><div class="cap">{caption}</div><div class="bar">{"".join(segs)}</div></div>'

    legend = "".join(f'<span><i style="background:var(--s{i})"></i>{esc(name(k))}</span>' for i, (k, _) in enumerate(order))
    small = [f'{name(k)} {round((v[f] or 0) * 100)}% of {what}' for k, v in order
             for f, what in (("share_of_sessions", "sessions"), ("share_of_active_time", "time")) if (v[f] or 0) * 100 < 9]
    if small:
        legend += f'<span>{esc("; ".join(small))}</span>'
    by_month = stats.get("source_by_month") or {}
    fields = ["coverage.sources[].share_of_sessions", "coverage.sources[].share_of_active_time"]
    title = f"{name(order[0][0])} had your heart all year."
    if by_month:
        months = sorted(by_month)
        first = max(by_month[months[0]], key=by_month[months[0]].get)
        last = max(by_month[months[-1]], key=by_month[months[-1]].get)
        if first != last:
            title = f"You opened the year on {name(first)}. You closed it on {name(last)}."
            fields.append("source_by_month")
    by_time = max(order, key=lambda kv: kv[1]["share_of_active_time"] or 0)
    zing = (f"{name(order[0][0])} got the most visits. {name(by_time[0])} got the most hours."
            if by_time[0] != order[0][0] else f"{name(order[0][0])} got the most visits and the most hours.")
    body = (kick("your rotation") + f'<h1 style="--fit:{headline_size(title)}px">{esc(title)}</h1>'
            f'<div class="zing">{esc(zing)}</div><div class="grow"></div>'
            + bar("share of sessions", "share_of_sessions") + bar("share of active time", "share_of_active_time")
            + f'<div class="legend" style="margin-top:22px">{legend}</div>')
    return {"id": "ai-mix", "html": body, "fields": fields, "neutral": True}


def card_projects(stats):
    if not supports(stats, "project") or not stats["top_projects"]:
        return None
    named = [p for p in stats["top_projects"] if p["project"] != "Other projects"]
    other = [p for p in stats["top_projects"] if p["project"] == "Other projects"]
    if not named:
        return None
    rows = [(p["project"], p["active_seconds"], hours(p["active_seconds"])) for p in named[:5]]
    if other:
        rows.append(("Everything else", other[0]["active_seconds"], hours(other[0]["active_seconds"])))
    count = stats["totals"].get("projects")
    zing = f"Out of {count:,} projects this year, these got the most of you." if count else "These got the most of you."
    body = kick("top of your charts") + f'<div class="unit" style="margin-top:36px">Your most-played projects.</div><div class="zing">{zing}</div>' + ranked(rows)
    return {"id": "projects", "html": body, "fields": ["top_projects[].project", "top_projects[].active_seconds", "totals.projects"]}


def card_tools(stats):
    if not supports(stats, "tools") or len(stats["top_tools"]) < 2:
        return None
    top = stats["top_tools"][:6]
    lead = top[0]["calls"] / (top[1]["calls"] or 1)
    zing = f'{top[0]["tool"]}, by a mile.' if lead >= 2 else "A close race at the top."
    body = (kick("most reached-for") + f'<div class="unit" style="margin-top:36px">The tools your AI grabbed most.</div><div class="zing">{esc(zing)}</div>'
            + ranked([(x["tool"], x["calls"], f'{x["calls"]:,} calls') for x in top]))
    return {"id": "tools", "html": body, "fields": ["top_tools[].tool", "top_tools[].calls"]}


# ---- personality cards ---------------------------------------------------

def load_cards(stats, draft):
    path = ROOT / "cards.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    if data.get("mode") != stats["mode"]:
        print(f'cards.json is {data.get("mode")} mode but stats.json is {stats["mode"]} mode: skipping card text.')
        return {}
    keep = ("approved", "pending") if draft else ("approved",)
    return {c["id"]: c for c in data["cards"] if c.get("status") in keep}


def unquote(text):
    return text.strip().strip('"“”')


def personality(chosen):
    out = []
    for cid in ("catchphrase", "promotion", "weirdly_good_at", "signature_move", "smallest_hill"):
        c = chosen.get(cid)
        if not c:
            continue
        head = c["headline"]
        if cid == "catchphrase":
            said = unquote(head)
            main = f'<div class="quote" style="--fit:{headline_size(said)}px">{esc(said)}</div>'
        else:
            main = f'<h1 style="--fit:{headline_size(head)}px">{esc(head)}</h1>'
        body = kick(KICKERS[cid]) + '<div class="mid">' + main + (f'<p class="body">{esc(c["body"])}</p>' if c.get("body") else "") + "</div>"
        out.append({"id": cid.replace("_", "-"), "html": body, "fields": [], "pending": c["status"] == "pending"})
    moves = [chosen[k] for k in ("biggest_move_1", "biggest_move_2", "biggest_move_3") if k in chosen]
    if moves:
        items = "".join(f'<div class="item"><div class="n">{i}</div><div><h2>{esc(m["headline"])}</h2>'
                        f'<p>{esc(m.get("body") or "")}</p></div></div>' for i, m in enumerate(moves, 1))
        label = "your biggest build" if len(moves) == 1 else f"your top {len(moves)} builds"
        out.append({"id": "top-builds", "html": kick(label) + f'<div class="top3">{items}</div>', "fields": [],
                    "pending": any(m["status"] == "pending" for m in moves)})
    return out


def persona_facts(stats):
    t, pid = stats["totals"], stats["persona"]["id"]
    shipped, streak, late = stats.get("shipped") or {}, stats["longest_streak"], stats["late_night"]
    tools = sum(1 for v in stats["coverage"]["sources"].values() if v["share_of_sessions"] >= 0.10)
    pool = {
        "prs": (f'{shipped.get("pull_requests", 0):,}', "pull requests", "shipped.pull_requests"),
        "repos": (f'{shipped.get("repositories", 0):,}', "repos touched", "shipped.repositories"),
        "streak": (str(streak["days"]), "day streak", "longest_streak.days"),
        "days": (f'{t["active_days"]:,}', "days you showed up", "totals.active_days"),
        "late": (f'{round((late["share"] or 0) * 100)}%', "messages after 10 pm", "late_night.share"),
        "weekend": (f'{t.get("weekend_sessions", 0):,}', "weekend sessions", "totals.weekend_sessions"),
        "tools": (str(tools), "AIs in steady rotation", "coverage.sources[].share_of_sessions"),
        "mins": (str(round(t["active_seconds"] / 60 / max(t["sessions"], 1))), "active minutes a session", "totals.active_seconds"),
        "projects": (f'{t.get("projects", 0):,}', "projects", "totals.projects"),
    }
    picks = {"shipper": ("prs", "repos", "projects"), "regular": ("streak", "days", "projects"),
             "night_shift": ("late", "streak", "days"), "weekender": ("weekend", "days", "projects"),
             "mixologist": ("tools", "days", "projects"), "deep_diver": ("mins", "days", "projects"),
             "explorer": ("projects", "days", "tools")}[pid]
    return [pool[k] for k in picks]


def card_persona(stats):
    if "persona" not in stats:
        return None
    title, line = PERSONAS[stats["persona"]["id"]]
    facts = persona_facts(stats)
    cells = "".join(f"<div><b>{esc(v)}</b><span>{esc(label)}</span></div>" for v, label, _ in facts)
    body = (kick("your ai type") + f'<div class="mid" style="padding-bottom:0"><div class="badge">you are</div>'
            f'<h1 style="--fit:{min(headline_size(title), fit(title, 900, 0.56))}px;margin-top:22px">{esc(title)}</h1>'
            f'<p class="body">{esc(line)}</p></div><div class="facts">{cells}</div>')
    return {"id": "ai-type", "html": body, "fields": ["persona.id"] + [f for _, _, f in facts]}


def card_poster(stats, chosen, name):
    """The one card to share: what got built first, usage totals nowhere."""
    year = stats["window"]["end"][:4]
    title, _ = PERSONAS[stats["persona"]["id"]]
    fields = ["persona.id"]
    shipped = stats.get("shipped") or {}
    summary = chosen.get("summary")
    moves = [chosen[k] for k in ("biggest_move_1", "biggest_move_2", "biggest_move_3") if k in chosen]
    parts = [kick(f"{name}'s {year} with ai" if name else f"my {year} with ai"),
             f'<h1 style="--fit:{min(120, fit(title, 720, 0.56))}px;margin-top:34px">{esc(title)}</h1>']
    if summary:
        parts.append(f'<p class="body" style="font-size:34px;margin-top:18px;max-width:760px">{esc(summary["headline"])}.</p>')
    if moves:
        parts.append('<div class="list">' + "".join(f'<div><b>{i}</b><span>{esc(m["headline"])}</span></div>' for i, m in enumerate(moves, 1)) + "</div>")
    if "catchphrase" in chosen:
        parts.append(f'<div class="said"><i>on repeat</i>&ldquo;{esc(unquote(chosen["catchphrase"]["headline"]))}&rdquo;</div>')
    facts = []
    if supports(stats, "pull_requests") and shipped.get("pull_requests"):
        facts += [(f'{shipped["pull_requests"]:,}', "pull requests shipped"), (f'{shipped["repositories"]:,}', "repos")]
        fields += ["shipped.pull_requests", "shipped.repositories"]
    if stats["longest_streak"]["days"]:
        facts.append((str(stats["longest_streak"]["days"]), "day streak"))
        fields.append("longest_streak.days")
    parts.append('<div class="facts">' + "".join(f"<div><b>{esc(v)}</b><span>{esc(l)}</span></div>" for v, l in facts) + "</div>")
    pending = any(c.get("status") == "pending" for c in [summary, *moves] if c)
    return {"id": "share-card", "html": "".join(parts), "fields": fields, "pending": pending}


def coverage_text(stats):
    """What the recap covers, written to coverage.md beside the cards."""
    cov = stats["coverage"]
    lines = ["# What this recap covers", "",
             f'- Window: {stats["window"]["start"]} through {stats["window"]["end"]} ({stats["timezone"]})',
             f'- {plural(cov["accounts"], "account")}, {plural(cov["tools"], "tool")}'
             + (". Shared accounts only." if cov["shared_accounts_only"] else ". Every account (private mode)."), "",
             "| Tool | First session | Last activity | Sessions |", "|---|---|---|---|"]
    lines += [f'| {SOURCE_NAMES.get(k, k)} | {v["first_session"]} | {v["last_activity"]} | {v["sessions"]} |'
              for k, v in cov["sources"].items()]
    lines += ["", "Counting rules are in METHODOLOGY.md, in this folder."]
    return "\n".join(lines) + "\n"


def build_cards(stats, draft=False, name=None):
    if not stats["totals"]["sessions"]:
        return []
    chosen = load_cards(stats, draft)
    cards = [card_title(stats, name), card_open(stats, name), card_time(stats), card_weekday(stats), card_streak(stats), card_late(stats),
             card_mix(stats), card_projects(stats), card_tools(stats)]
    cards += personality(chosen)
    cards += [card_persona(stats), card_poster(stats, chosen, name)]
    return [c for c in cards if c]


def card_html(card, index, total, theme, stats):
    year = stats["window"]["end"][:4]
    if card.get("neutral"):
        bg, ink, accent, series = NEUTRAL[theme]
        extra = "".join(f"--s{i}:{c};" for i, c in enumerate(series)) + "--t3:#111;"
    else:
        colors = THEME_COLORS[theme]
        bg, ink, accent = colors[(index - 1) % len(colors)]
        extra = ""
    ribbon = " ".join(w for w in ("private" if stats["mode"] == "private" else "", "draft" if card.get("pending") else "") if w)
    if card.get("bare"):
        return (f'<div class="card cover" style="--bg:{bg};--ink:{ink};--a:{accent}">' + card["html"]
                + (f'<div class="wm">{ribbon}</div>' if ribbon else "") + "</div>")
    return (f'<div class="card" style="--bg:{bg};--ink:{ink};--a:{accent};{extra}">' + SHAPES[(index * 5) % len(SHAPES)]
            + card["html"] + f'<div class="foot"><span>hindsight {year}</span><span>{index} / {total}</span></div>'
            + (f'<div class="wm">{ribbon}</div>' if ribbon else "") + "</div>")


def page_html(bodies):
    faces = "".join(
        f'@font-face{{font-family:"{family}";src:url("{(FONTS / file).as_uri()}") format("truetype");font-weight:100 900}}'
        for family, file in (("Inter", "Inter.ttf"), ("Inter Tight", "InterTight.ttf")))
    css = faces + (THEMES / "base.css").read_text()
    return f'<!doctype html><meta charset="utf-8"><style>@page{{size:1080px 1080px;margin:0}}{css}</style>' + "".join(bodies)


def render(stats, theme, out, draft=False, name=None):
    cards = build_cards(stats, draft, name)
    if not cards:
        print("Nothing to render: stats.json has no sessions.")
        return
    out.mkdir(parents=True, exist_ok=True)
    for old in list(out.glob("*.png")) + list(out.glob("*.pdf")):
        old.unlink()
    bodies = [card_html(c, i, len(cards), theme, stats) for i, c in enumerate(cards, 1)]
    # Render from a local file so the bundled fonts load. Page scripts are off and the
    # browser is offline: card text comes from your own data, and nothing should phone out.
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        source = Path(tmp) / "recap.html"
        source.write_text(page_html(bodies), encoding="utf-8")
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1080, "height": 1080}, java_script_enabled=False, offline=True)
        page = context.new_page()
        page.goto(source.as_uri(), wait_until="load")
        shots = page.locator(".card")
        for i, card in enumerate(cards, 1):
            shots.nth(i - 1).screenshot(path=str(out / f"{i:02d}-{card['id']}.png"))
        page.pdf(path=str(out / "recap.pdf"), width="1080px", height="1080px", print_background=True)
        browser.close()
    manifest = [{"file": f"{i:02d}-{c['id']}.png", "stats_fields": c["fields"]} for i, c in enumerate(cards, 1)]
    (out / "cards-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (out / "coverage.md").write_text(coverage_text(stats))
    (out / "METHODOLOGY.md").write_text((ROOT / "METHODOLOGY.md").read_text())
    print(f"{theme}: {len(cards)} cards + recap.pdf -> {out.relative_to(ROOT)}")


def main():
    import yaml
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--theme", choices=["day", "night", "both"], help="default: theme in config.yaml")
    parser.add_argument("--draft", action="store_true",
                        help="also render cards still pending review, marked as drafts, into a separate folder")
    args = parser.parse_args()
    stats = json.loads((ROOT / "stats.json").read_text())
    cfg_path = ROOT / "config.yaml"
    cfg = yaml.safe_load(cfg_path.read_text()) if cfg_path.exists() else {}
    theme = args.theme or cfg.get("theme") or "both"
    if theme not in ("day", "night", "both"):
        theme = "both"
    for name in (["day", "night"] if theme == "both" else [theme]):
        folder = name + ("-draft" if args.draft else "")
        render(stats, name, ROOT / "output" / stats["mode"] / folder, args.draft, cfg.get("name"))


if __name__ == "__main__":
    main()
