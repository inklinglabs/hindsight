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
SOURCE_NAMES = {"claude_code": "Claude Code", "claude_chat": "Claude", "chatgpt": "ChatGPT", "gemini": "Gemini"}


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


def coverage_line(stats):
    cov = stats["coverage"]
    parts = []
    for name, src in cov["sources"].items():
        parts.append(f"{SOURCE_NAMES.get(name, name)}, {nice_date(src['first_session'])} to "
                     f"{nice_date(src['last_activity'], year=True)}")
    scope = f"Across {plural(cov['accounts'], 'account')} and {plural(cov['tools'], 'tool')}."
    if cov["shared_accounts_only"]:
        scope += " Shared accounts only."
    return scope + " " + "; ".join(parts) + "."


def supports(stats, field):
    """True when every source in the recap can supply this field."""
    srcs = stats["coverage"]["sources"].values()
    return bool(srcs) and all(s["fields"].get(field) for s in srcs)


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
        top = stats["top_projects"][:5]
        cards.append({
            "id": "projects", "section": "Top projects", "label": "Where the time went",
            "title": top[0]["project"],
            "rows": [(p["project"], hours(p["active_seconds"])) for p in top],
            "fields": ["top_projects[0:5].project", "top_projects[0:5].active_seconds"],
        })
    if supports(stats, "tools") and stats["top_tools"]:
        top = stats["top_tools"][:5]
        cards.append({
            "id": "tools", "section": "Most-used tools", "label": "The tool you reached for most",
            "title": top[0]["tool"],
            "rows": [(x["tool"], f"{x['calls']:,} calls") for x in top],
            "fields": ["top_tools[0:5].tool", "top_tools[0:5].calls"],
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


def fit(text, width=912, ratio=0.6):
    """Largest font size (px) at which text fits the card width on one line."""
    return int(width / (max(len(text), 1) * ratio))


def card_html(card, index, total, accent, stats):
    year = stats["window"]["end"][:4]
    private = " private" if stats["mode"] == "private" else ""
    parts = [f'<div class="card{private}" style="--a:{accent};--fit:{fit(card.get("big") or card.get("title"))}px">',
             f'<div class="top"><span>Hindsight {year}</span><span>{index:02d} / {esc(card["section"])}</span></div>',
             f'<div class="label">{esc(card["label"])}</div>']
    if "big" in card:
        parts.append(f'<div class="big">{esc(card["big"])}</div><div class="unit">{esc(card["unit"])}</div>')
    else:
        parts.append(f'<h1>{esc(card["title"])}</h1>')
    parts.append('<div class="rows">')
    parts += [f'<div class="row"><span>{esc(k)}</span><b>{esc(v)}</b></div>' for k, v in card["rows"]]
    parts.append(f'</div><div class="foot">{esc(coverage_line(stats))}</div>')
    if stats["mode"] == "private":
        parts.append('<div class="wm">private</div>')
    parts.append("</div>")
    return "".join(parts)


def page_html(theme, bodies):
    css = (THEMES / "base.css").read_text() + (THEMES / f"{theme}.css").read_text()
    return f'<!doctype html><meta charset="utf-8"><style>@page{{size:1080px 1080px;margin:0}}{css}</style>' + "".join(bodies)


def render(stats, theme, out):
    cards = build_cards(stats)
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
    args = parser.parse_args()
    stats = json.loads((ROOT / "stats.json").read_text())
    cfg_path = ROOT / "config.yaml"
    cfg = yaml.safe_load(cfg_path.read_text()) if cfg_path.exists() else {}
    theme = args.theme or cfg.get("theme") or "both"
    for name in (["ledger", "signal"] if theme == "both" else [theme]):
        render(stats, name, ROOT / "output" / stats["mode"] / name)


if __name__ == "__main__":
    main()
