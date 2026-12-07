#!/usr/bin/env python3

"""Stage 3: turn stats.json and approved cards into 1080x1080 PNG cards and a PDF.

The recap is framed as release notes for the person's year. Numbers cards
are charts drawn from stats.json; the fields each card used are written to
cards-manifest.json next to the images. A card is skipped when no source
supplies its fields. The first card says how many accounts and tools are
covered; the real date range for each source goes in coverage.md, written
beside the images with a copy of METHODOLOGY.md. Private-mode output is
always watermarked.
"""
import argparse
import html
import json
from datetime import date, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
THEMES = Path(__file__).resolve().parent / "themes"
PALETTES = {
    "ledger": ["#ff5a36", "#2f6bff", "#ffc21a", "#19b37a", "#ff7ab8", "#8f7bff"],
    "signal": ["#c8ff2e", "#ff4fa3", "#39d0ff", "#ffb020", "#9d8cff", "#3dffb0"],
}
SOURCE_NAMES = {"claude_code": "Claude Code", "claude_chat": "Claude", "chatgpt": "ChatGPT",
                "gemini": "Gemini", "gemini_cli": "Gemini CLI"}
# Release-notes framing for each qualitative card id.
KICKERS = {
    "catchphrase": "most-run command", "promotion": "role renamed", "weirdly_good_at": "undocumented feature",
    "signature_move": "default behavior", "smallest_hill": "won't fix",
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
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def supports(stats, field):
    """True when at least one source in the recap supplies this field."""
    return any(s["fields"].get(field) for s in stats["coverage"]["sources"].values())


def fit(text, width=920, ratio=0.6, cap=10_000):
    """Largest font size (px) at which text fits the card width on one line."""
    return min(cap, int(width / (max(len(text), 1) * ratio)))


def headline_size(text):
    n = len(text)
    return 116 if n <= 24 else 96 if n <= 45 else 78 if n <= 70 else 62


def kick(text):
    return f'<div class="kick"><i>##</i> {esc(text)}</div>'


def cells(pairs):
    return '<div class="cells">' + "".join(f"<div><b>{esc(k)}</b><span>{esc(v)}</span></div>" for k, v in pairs) + "</div>"


def hbars(rows):
    """rows: [(name, value, label)]; the first row is highlighted."""
    top = max(v for _, v, _ in rows) or 1
    out = ['<div class="hbars">']
    for i, (name, value, label) in enumerate(rows):
        kind = " other" if name == "Other projects" else " hi" if i == 0 else ""
        out.append(f'<div class="hbar{kind}"><div class="rowname"><span>{esc(name)}</span>'
                   f'<b>{esc(label)}</b></div><div class="track"><div class="fill" style="width:{value / top * 100:.1f}%"></div></div></div>')
    return "".join(out) + "</div>"


# ---- numbers cards -------------------------------------------------------

def card_numbers(stats):
    t, cov = stats["totals"], stats["coverage"]
    start, end = date.fromisoformat(stats["window"]["start"]), date.fromisoformat(stats["window"]["end"])
    months, d = [], start.replace(day=1)
    while d <= end:
        months.append(d)
        d = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    counts = [stats["by_month"].get(m.strftime("%Y-%m"), {}).get("sessions", 0) for m in months]
    top = max(counts) or 1
    bars = "".join(f'<div class="{"hi" if m.strftime("%Y-%m") == stats["busiest_month"] else ""}" '
                   f'style="height:{c / top * 100:.1f}%"></div>' for m, c in zip(months, counts))
    axis = "".join(f"<span>{m.strftime('%b')}</span>" for m in months)
    big = f"{t['sessions']:,}"
    body = (kick("sessions this year") + f'<div class="big" style="--fit:{fit(big)}px">{big}</div>'
            f'<div class="unit">sessions, busiest in {date.fromisoformat(stats["busiest_month"] + "-01").strftime("%B")}</div>'
            f'<div class="cols">{bars}</div><div class="axis">{axis}</div>'
            + cells([("active time", hours(t["active_seconds"])), ("busiest day", stats["busiest_weekday"]),
                     ("covers", f'{plural(cov["accounts"], "shared account" if cov["shared_accounts_only"] else "account")}, '
                                f'{plural(cov["tools"], "tool")}')]))
    return {"id": "numbers", "html": body,
            "fields": ["totals.sessions", "totals.active_seconds", "by_month", "busiest_month", "busiest_weekday",
                       "coverage.accounts", "coverage.tools"]}


def card_streak(stats):
    streak, t = stats["longest_streak"], stats["totals"]
    if not streak["days"] or "active_dates" not in stats:
        return None
    active = set(stats["active_dates"])
    run_start, run_end = streak["start"], streak["end"]
    start, end = date.fromisoformat(stats["window"]["start"]), date.fromisoformat(stats["window"]["end"])
    d = start - timedelta(days=(start.weekday() + 1) % 7)  # back to Sunday
    squares = []
    while d <= end or d.weekday() != 6:
        iso = d.isoformat()
        cls = "off" if d < start or d > end else "run" if run_start <= iso <= run_end else "on" if iso in active else ""
        squares.append(f'<i class="{cls}"></i>')
        d += timedelta(days=1)
    big = str(streak["days"])
    body = (kick("longest uptime") + f'<div class="big" style="--fit:{fit(big)}px">{big}</div>'
            f'<div class="unit">days in a row, {nice_date(run_start)} to {nice_date(run_end)}</div>'
            f'<div class="heat">{"".join(squares)}</div>'
            '<div class="legend"><span><i style="background:var(--a)"></i>longest streak</span>'
            '<span><i style="background:var(--mid)"></i>active day</span>'
            f'<span><i style="background:var(--faint)"></i>quiet day</span><span>{nice_date(start.isoformat())} to {nice_date(end.isoformat())}, each column is a week</span></div>'
            + cells([("days active", str(t["active_days"])), ("of", f"{(end - start).days + 1} days")]))
    return {"id": "streak", "html": body,
            "fields": ["longest_streak.days", "longest_streak.start", "longest_streak.end", "active_dates", "totals.active_days"]}


def card_projects(stats):
    if not supports(stats, "project") or not stats["top_projects"]:
        return None
    named = [p for p in stats["top_projects"] if p["project"] != "Other projects"]
    other = [p for p in stats["top_projects"] if p["project"] == "Other projects"]
    top = (named[:5] + other) if other else named[:6]
    if not named:
        return None
    rows = [(p["project"], p["active_seconds"], hours(p["active_seconds"])) for p in top]
    title = named[0]["project"]
    body = (kick("where the time went") + f'<h1 style="--fit:{min(headline_size(title), fit(title))}px">{esc(title)}</h1>'
            + hbars(rows))
    return {"id": "projects", "html": body, "fields": ["top_projects[].project", "top_projects[].active_seconds"]}


def card_tools(stats):
    if not supports(stats, "tools") or not stats["top_tools"]:
        return None
    top = stats["top_tools"][:6]
    title = top[0]["tool"]
    body = (kick("most-called tool") + f'<h1 style="--fit:{min(headline_size(title), fit(title))}px">{esc(title)}</h1>'
            + hbars([(x["tool"], x["calls"], f'{x["calls"]:,} calls') for x in top]))
    return {"id": "tools", "html": body, "fields": ["top_tools[].tool", "top_tools[].calls"]}


def card_mix(stats):
    sources = stats["coverage"]["sources"]
    if not 2 <= len(sources) <= 4:  # four validated series colors; more would need a new palette
        return None
    ranked = sorted(sources.items(), key=lambda kv: -kv[1]["sessions"])
    name = lambda key: SOURCE_NAMES.get(key, key)

    def bar(caption, field):
        segs = []
        for i, (key, v) in enumerate(ranked, 1):
            share = (v[field] or 0) * 100
            label = f"{round(share)}%" if share >= 9 else ""
            segs.append(f'<div style="width:{share:.2f}%;background:var(--s{i});color:var(--t{i},#fff)">{label}</div>')
        return f'<div class="stack"><div class="cap">{caption}</div><div class="bar">{"".join(segs)}</div></div>'

    legend = "".join(f'<span><i style="background:var(--s{i})"></i>{esc(name(k))}</span>' for i, (k, _) in enumerate(ranked, 1))
    small = [f'{name(k)} {round((v[f] or 0) * 100)}% of {what}' for k, v in ranked
             for f, what in (("share_of_sessions", "sessions"), ("share_of_active_time", "time")) if (v[f] or 0) * 100 < 9]
    if small:
        legend += f'<span>{esc("; ".join(small))}</span>'
    title = name(ranked[0][0])
    body = (kick("your ai mix") + f'<h1 style="--fit:{headline_size(title)}px">{esc(title)} opened the most sessions</h1>'
            '<div class="grow"></div>' + bar("share of sessions", "share_of_sessions") + bar("share of active time", "share_of_active_time")
            + f'<div class="legend" style="margin-top:26px">{legend}</div>')
    return {"id": "ai-mix", "html": body,
            "fields": ["coverage.sources[].share_of_sessions", "coverage.sources[].share_of_active_time"]}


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
    big = f"{round(late['share'] * 100)}%"
    body = (kick("after hours") + f'<div class="big" style="--fit:{fit(big)}px">{big}</div>'
            '<div class="unit">of your messages were sent between 10 pm and 5 am</div>'
            f'<div class="cols">{bars}</div><div class="axis">{axis}</div>'
            '<div class="legend"><span><i style="background:var(--a)"></i>late night</span>'
            '<span><i style="background:var(--mid)"></i>rest of the day</span><span>messages by hour sent</span></div>'
            + cells([("late-night messages", f"{late['user_messages']:,}"), ("all messages", f"{late['all_user_messages']:,}")]))
    return {"id": "late-night", "html": body,
            "fields": ["late_night.share", "late_night.user_messages", "late_night.all_user_messages", "by_hour"]}


# ---- qualitative cards ---------------------------------------------------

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


def qualitative(stats, chosen):
    out = []
    for cid in ("catchphrase", "promotion", "weirdly_good_at", "signature_move", "smallest_hill"):
        c = chosen.get(cid)
        if not c:
            continue
        head = c["headline"]
        if cid == "catchphrase":
            said = unquote(head)
            main = f'<div class="prompt" style="--fit:{min(104, fit(said, 900, 0.62))}px"><i>&gt;</i>{esc(said)}<u></u></div>'
        elif cid == "promotion":
            main = f'<h1 style="--fit:{headline_size(head)}px"><span style="color:var(--a)">+</span> {esc(head)}</h1>'
        else:
            main = f'<h1 style="--fit:{headline_size(head)}px">{esc(head)}</h1>'
        chip = '<div class="chip">status: working as intended</div>' if cid == "smallest_hill" else ""
        body = (kick(KICKERS[cid]) + '<div class="mid">' + main
                + (f'<p class="body">{esc(c["body"])}</p>' if c.get("body") else "") + chip + "</div>")
        out.append({"id": cid.replace("_", "-"), "html": body, "fields": [], "pending": c["status"] == "pending"})

    moves = [chosen[k] for k in ("biggest_move_1", "biggest_move_2", "biggest_move_3") if k in chosen]
    if moves:
        entries = "".join(
            f'<div class="stop"><div class="when">{esc(m["section"].split(":")[-1].strip()[:3].lower())}</div>'
            f'<div class="what"><h2>{esc(m["headline"])}</h2><p>{esc(m.get("body") or "")}</p></div></div>' for m in moves)
        out.append({"id": "changelog", "html": kick("changelog") + f'<div class="timeline">{entries}</div>', "fields": [],
                    "pending": any(m["status"] == "pending" for m in moves)})

    if "summary" in chosen:
        c, heroes, fields, small = chosen["summary"], "", [], []
        shipped = stats.get("shipped") or {}
        if supports(stats, "pull_requests") and shipped.get("pull_requests"):
            heroes = ('<div class="heroes">'
                      f'<div><b>{shipped["pull_requests"]:,}</b><span>pull request{"" if shipped["pull_requests"] == 1 else "s"}</span></div>'
                      f'<div><b>{shipped["repositories"]:,}</b><span>repo{"" if shipped["repositories"] == 1 else "s"}</span></div></div>')
            fields += ["shipped.pull_requests", "shipped.repositories"]
        if "promotion" in chosen:
            small.append(("signed off as", chosen["promotion"]["headline"]))
        if "catchphrase" in chosen:
            small.append(("last words", unquote(chosen["catchphrase"]["headline"])))
        year = stats["window"]["end"][:4]
        body = (kick(f"release notes, {year}") + f'<h1 style="--fit:68px">{esc(c["headline"])}</h1>'
                + (f'<p class="body" style="font-size:34px;margin-top:22px">{esc(c["body"])}</p>' if c.get("body") else "")
                + '<div class="grow"></div>' + heroes + (cells(small) if small else ""))
        out.append({"id": "summary", "html": body, "fields": fields, "pending": c["status"] == "pending"})
    return out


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


def build_cards(stats, draft=False):
    if not stats["totals"]["sessions"]:
        return []
    cards = [card_numbers(stats), card_streak(stats), card_projects(stats), card_tools(stats), card_mix(stats), card_late(stats)]
    cards += qualitative(stats, load_cards(stats, draft))
    return [c for c in cards if c]


def card_html(card, index, total, accent, stats):
    year = stats["window"]["end"][:4]
    ribbon = " ".join(w for w in ("private" if stats["mode"] == "private" else "", "draft" if card.get("pending") else "") if w)
    return (f'<div class="card{" private" if ribbon else ""}" style="--a:{accent}">'
            f'<div class="top"><span>hindsight {year}</span><span>{index:02d}/{total:02d}</span></div>'
            + card["html"] + (f'<div class="wm">{ribbon}</div>' if ribbon else "") + "</div>")


def page_html(theme, bodies):
    css = (THEMES / "base.css").read_text() + (THEMES / f"{theme}.css").read_text()
    return f'<!doctype html><meta charset="utf-8"><style>@page{{size:1080px 1080px;margin:0}}{css}</style>' + "".join(bodies)


def render(stats, theme, out, draft=False):
    cards = build_cards(stats, draft)
    if not cards:
        print("Nothing to render: stats.json has no sessions.")
        return
    out.mkdir(parents=True, exist_ok=True)
    for old in list(out.glob("*.png")) + list(out.glob("*.pdf")):
        old.unlink()
    palette = PALETTES[theme]
    bodies = [card_html(c, i + 1, len(cards), palette[i % len(palette)], stats) for i, c in enumerate(cards)]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1080})
        for i, (card, body) in enumerate(zip(cards, bodies), 1):
            page.set_content(page_html(theme, [body]))
            page.screenshot(path=str(out / f"{i:02d}-{card['id']}.png"))
        page.set_content(page_html(theme, bodies))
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
    parser.add_argument("--theme", choices=["ledger", "signal", "both"], help="default: theme in config.yaml")
    parser.add_argument("--draft", action="store_true",
                        help="also render cards still pending review, marked as drafts, into a separate folder")
    args = parser.parse_args()
    stats = json.loads((ROOT / "stats.json").read_text())
    cfg_path = ROOT / "config.yaml"
    cfg = yaml.safe_load(cfg_path.read_text()) if cfg_path.exists() else {}
    theme = args.theme or cfg.get("theme") or "both"
    for name in (["ledger", "signal"] if theme == "both" else [theme]):
        folder = name + ("-draft" if args.draft else "")
        render(stats, name, ROOT / "output" / stats["mode"] / folder, args.draft)


if __name__ == "__main__":
    main()
