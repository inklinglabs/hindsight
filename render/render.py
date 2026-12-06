#!/usr/bin/env python3

"""Stage 3: turn stats.json into 1080x1080 PNG cards and a combined PDF.

Every number on a card comes from a named field in stats.json; the fields
each card used are written to cards-manifest.json next to the images. A
card is skipped when the sources behind it cannot supply its fields.
Private-mode stats always render with a "private" watermark.
"""
import argparse
import html
import json
from datetime import date
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
THEMES = Path(__file__).resolve().parent / "themes"
PALETTES = {
    "ledger": ["#ff5a36", "#2f6bff", "#ffc21a", "#19b37a", "#ff7ab8", "#8f7bff"],
    "signal": ["#c8ff2e", "#ff4fa3", "#39d0ff", "#ffb020", "#9d8cff", "#3dffb0"],
}
SOURCE_NAMES = {"claude_code": "Claude Code", "claude_chat": "Claude", "chatgpt": "ChatGPT", "gemini": "Gemini", "gemini_cli": "Gemini CLI"}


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


def coverage_line(stats, field=None):
    """What a card covers. With a field, only the sources that supply it are named."""
    cov = stats["coverage"]
    parts = []
    for name, src in cov["sources"].items():
        if field and not src["fields"].get(field):
            continue
        parts.append(f"{SOURCE_NAMES.get(name, name)}, {nice_date(src['first_session'])} to "
                     f"{nice_date(src['last_activity'], year=True)}")
    scope = f"Across {plural(cov['accounts'], 'account')} and {plural(cov['tools'], 'tool')}."
    if cov["shared_accounts_only"]:
        scope += " Shared accounts only."
    return scope + " " + "; ".join(parts) + "."


def supports(stats, field):
    """True when at least one source in the recap supplies this field."""
    return any(s["fields"].get(field) for s in stats["coverage"]["sources"].values())


def build_cards(stats):
    """Return card specs. Each lists the stats.json fields its numbers came from."""
    t, cards = stats["totals"], []
    if not t["sessions"]:
        return cards
    month = date.fromisoformat(stats["busiest_month"] + "-01").strftime("%B")
    cards.append({
        "id": "numbers", "section": "The numbers", "label": "This year you showed up for",
        "big": f"{t['sessions']:,}", "unit": "sessions" if t["sessions"] != 1 else "session",
        "rows": [("Active time", hours(t["active_seconds"])), ("Busiest day", stats["busiest_weekday"]),
                 ("Busiest month", month)],
        "fields": ["totals.sessions", "totals.active_seconds", "busiest_weekday", "busiest_month"],
    })
    streak = stats["longest_streak"]
    if streak["days"]:
        cards.append({
            "id": "streak", "section": "Longest streak", "label": "You kept coming back for",
            "big": str(streak["days"]), "unit": "days in a row" if streak["days"] != 1 else "day",
            "rows": [("From", nice_date(streak["start"])), ("Through", nice_date(streak["end"])),
                     ("Days active, all told", str(t["active_days"]))],
            "fields": ["longest_streak.days", "longest_streak.start", "longest_streak.end", "totals.active_days"],
        })
    if supports(stats, "project") and stats["top_projects"]:
        named = [p for p in stats["top_projects"] if p["project"] != "Other projects"]
        other = [p for p in stats["top_projects"] if p["project"] == "Other projects"]
        top = named[:4] + other if other else named[:5]
        cards.append({
            "id": "projects", "needs": "project", "section": "Top projects", "label": "Where the time went",
            "title": top[0]["project"],
            "rows": [(p["project"], hours(p["active_seconds"])) for p in top],
            "fields": ["top_projects[].project", "top_projects[].active_seconds"],
        })
    if supports(stats, "tools") and stats["top_tools"]:
        top = stats["top_tools"][:5]
        cards.append({
            "id": "tools", "needs": "tools", "section": "Most-used tools", "label": "The tool you reached for most",
            "title": top[0]["tool"],
            "rows": [(x["tool"], f"{x['calls']:,} calls") for x in top],
            "fields": ["top_tools[0:5].tool", "top_tools[0:5].calls"],
        })
    sources = stats["coverage"]["sources"]
    if len(sources) > 1:
        ranked = sorted(sources.items(), key=lambda kv: -kv[1]["sessions"])
        pct = lambda x: f"{round((x or 0) * 100)}%"
        cards.append({
            "id": "ai-mix", "section": "Your AI mix", "label": "The one you reached for most",
            "title": SOURCE_NAMES.get(ranked[0][0], ranked[0][0]),
            "rows": [(SOURCE_NAMES.get(name, name),
                      f'{pct(v["share_of_sessions"])} of sessions, {pct(v["share_of_active_time"])} of time')
                     for name, v in ranked],
            "fields": ["coverage.sources[].share_of_sessions", "coverage.sources[].share_of_active_time"],
        })
    late = stats["late_night"]
    if supports(stats, "message_timestamps") and late["share"] is not None:
        cards.append({
            "id": "late-night", "section": "Late night", "label": "After hours",
            "big": f"{round(late['share'] * 100)}%", "unit": "of your messages were sent between 10 pm and 5 am",
            "rows": [("Late-night messages", f"{late['user_messages']:,}"),
                     ("All messages", f"{late['all_user_messages']:,}")],
            "fields": ["late_night.share", "late_night.user_messages", "late_night.all_user_messages"],
        })
    return cards


def qualitative_cards(stats, cards_file, draft):
    """Approved cards from cards.json (pending ones too when drafting), with the summary card last."""
    if not cards_file.exists():
        return []
    data = json.loads(cards_file.read_text())
    if data.get("mode") != stats["mode"]:
        print(f'cards.json is {data.get("mode")} mode but stats.json is {stats["mode"]} mode: skipping card text.')
        return []
    keep = ("approved", "pending") if draft else ("approved",)
    chosen = {c["id"]: c for c in data["cards"] if c.get("status") in keep}
    out = []
    for cid, c in chosen.items():
        if cid == "summary":
            continue
        out.append({"id": cid.replace("_", "-"), "section": c["section"], "label": c["label"],
                    "title": c["headline"], "body": c.get("body"), "fields": [], "cover": False,
                    "pending": c["status"] == "pending"})
    if "summary" in chosen:
        c, rows, fields = chosen["summary"], [], []
        shipped = stats.get("shipped") or {}
        if supports(stats, "pull_requests") and shipped.get("pull_requests"):
            rows.append(("Shipped", f'{plural(shipped["pull_requests"], "pull request")} across '
                                    f'{plural(shipped["repositories"], "repo")}'))
            fields += ["shipped.pull_requests", "shipped.repositories"]
        if "promotion" in chosen:
            rows.append(("Unofficial title", chosen["promotion"]["headline"]))
        if "catchphrase" in chosen:
            rows.append(("Catchphrase", chosen["catchphrase"]["headline"]))
        out.append({"id": "summary", "section": c["section"], "label": c["label"], "title": c["headline"],
                    "body": c.get("body"), "rows": rows, "stack": True, "fields": fields,
                    "pending": c["status"] == "pending"})
    return out


def headline_size(text):
    n = len(text)
    return 104 if n <= 24 else 84 if n <= 45 else 66 if n <= 70 else 54


def fit(text, width=912, ratio=0.6):
    """Largest font size (px) at which text fits the card width on one line."""
    return int(width / (max(len(text), 1) * ratio))


def card_html(card, index, total, accent, stats):
    year = stats["window"]["end"][:4]
    ribbon = " ".join(w for w in ("private" if stats["mode"] == "private" else "", "draft" if card.get("pending") else "") if w)
    private = " private" if ribbon else ""
    size = headline_size(card["title"]) if "body" in card else fit(card.get("big") or card.get("title"))
    parts = [f'<div class="card{private}" style="--a:{accent};--fit:{size}px">',
             f'<div class="top"><span>Hindsight {year}</span><span>{index:02d} / {esc(card["section"])}</span></div>',
             f'<div class="label">{esc(card["label"])}</div>']
    if "big" in card:
        parts.append(f'<div class="big">{esc(card["big"])}</div><div class="unit">{esc(card["unit"])}</div>')
    else:
        parts.append(f'<h1>{esc(card["title"])}</h1>')
    if card.get("body"):
        parts.append(f'<p class="body">{esc(card["body"])}</p>')
    parts.append(f'<div class="rows{" stack" if card.get("stack") else ""}">')
    parts += [f'<div class="row"><span>{esc(k)}</span><b>{esc(v)}</b></div>' for k, v in card.get("rows", [])]
    parts.append(f'</div><div class="foot">{esc(coverage_line(stats, card.get("needs")))}</div>')
    if ribbon:
        parts.append(f'<div class="wm">{ribbon}</div>')
    parts.append("</div>")
    return "".join(parts)


def page_html(theme, bodies):
    css = (THEMES / "base.css").read_text() + (THEMES / f"{theme}.css").read_text()
    return f'<!doctype html><meta charset="utf-8"><style>@page{{size:1080px 1080px;margin:0}}{css}</style>' + "".join(bodies)


def render(stats, theme, out, draft=False):
    cards = build_cards(stats)
    if cards:
        cards += qualitative_cards(stats, ROOT / "cards.json", draft)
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
