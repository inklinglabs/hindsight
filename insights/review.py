#!/usr/bin/env python3

"""Stage 2b: the review gate. Nothing qualitative renders until you approve it.

  python -m insights.review                      show every card with its sources
  python -m insights.review --approve ID [ID..]  approve cards
  python -m insights.review --approve-all
  python -m insights.review --drop ID [ID..]
  python -m insights.review --edit ID --headline "..." [--body "..."]

cards.json holds the card text. review.json (private, never shared) holds
the session ids each card drew from. Edited cards go back to pending
checks and are approved by the edit, since the words are now yours.
"""
import argparse
import json

from collect.common import ROOT

from .rules import DASHES, QUALITATIVE_IDS, is_sensitive

CARDS, REVIEW, SAMPLE = ROOT / "cards.json", ROOT / "review.json", ROOT / "insights_input.json"


def problems(card, review, sample):
    """Rule violations that block approval."""
    out = []
    text = " ".join(str(card.get(k) or "") for k in ("label", "headline", "body"))
    if card["id"] not in QUALITATIVE_IDS:
        out.append("unknown card id")
    if DASHES.search(text):
        out.append("contains an em or en dash")
    if is_sensitive(text):
        out.append("touches a never-surface topic (health, family, finances, faith, HR)")
    by_id = {s["session_id"]: s for s in sample.get("sessions", [])}
    cited = (review.get(card["id"]) or {}).get("session_ids") or []
    if not cited:
        out.append("no source sessions recorded in review.json")
    missing = [sid for sid in cited if sid not in by_id]
    if missing:
        out.append(f"{len(missing)} cited session(s) are not in insights_input.json")
    if card["id"] == "catchphrase" and not card.get("edited"):
        quote = " ".join(card["headline"].strip('"“” ').split()).lower()
        said = " ".join(m["text"] for sid in cited if sid in by_id for m in by_id[sid]["messages"]).lower()
        if quote not in said:
            out.append("quote is not verbatim from the cited session")
    return out


def show(cards, review, sample):
    by_id = {s["session_id"]: s for s in sample.get("sessions", [])}
    for card in cards["cards"]:
        print(f'\n[{card["status"].upper()}] {card["id"]}')
        print(f'  {card.get("label", "")}')
        print(f'  {card["headline"]}')
        if card.get("body"):
            print(f'  {card["body"]}')
        for sid in (review.get(card["id"]) or {}).get("session_ids", []):
            s = by_id.get(sid)
            where = f'{s["date"]}, {s["project"]}, {s["source"]}/{s["account"]}' if s else "not in sample"
            print(f"    source: {sid[:8]} ({where})")
        for issue in problems(card, review, sample):
            print(f"    BLOCKED: {issue}")
    print("\nCheck by eye: no customer names, no colleague names you have not approved, nothing negative about a person.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--approve", nargs="+", default=[])
    parser.add_argument("--approve-all", action="store_true")
    parser.add_argument("--drop", nargs="+", default=[])
    parser.add_argument("--edit")
    parser.add_argument("--label")
    parser.add_argument("--headline")
    parser.add_argument("--body")
    args = parser.parse_args()
    if not CARDS.exists():
        raise SystemExit("No cards.json yet. Run the insights step first.")
    cards = json.loads(CARDS.read_text())
    review = json.loads(REVIEW.read_text()) if REVIEW.exists() else {}
    sample = json.loads(SAMPLE.read_text()) if SAMPLE.exists() else {}
    by_id = {c["id"]: c for c in cards["cards"]}
    for c in cards["cards"]:
        c.setdefault("status", "pending")

    if args.edit:
        card = by_id[args.edit]
        for field in ("label", "headline", "body"):
            if getattr(args, field) is not None:
                card[field] = getattr(args, field)
        card["edited"] = True
        card["status"] = "pending"  # an edit must pass the checks again
        args.approve.append(args.edit)
    targets = list(by_id) if args.approve_all else args.approve
    for cid in targets:
        issues = problems(by_id[cid], review, sample)
        if issues:
            print(f"{cid}: not approved ({'; '.join(issues)})")
        elif by_id[cid]["status"] != "dropped" or cid in args.approve:
            by_id[cid]["status"] = "approved"
    for cid in args.drop:
        by_id[cid]["status"] = "dropped"
    CARDS.write_text(json.dumps(cards, indent=2, ensure_ascii=False) + "\n")
    show(cards, review, sample)


if __name__ == "__main__":
    main()
