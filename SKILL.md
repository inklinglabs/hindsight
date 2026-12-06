---
name: hindsight
description: Build a year-end recap of the user's AI usage as shareable cards. Use when the user asks for their AI year in review, "hindsight", a recap of their Claude Code, Claude, ChatGPT or Gemini usage, or wants to re-run or re-render their recap cards.
---

# Hindsight

Run the three stages in order from the repo root. Use `.venv/bin/python`
for every command. Share mode is the default. Only add `--private` when
the user asks for the private version, and then add it to every command.

## 0. Setup (first run only)

1. `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/playwright install chromium`
2. If `config.yaml` is missing, copy `config.example.yaml` to it. Ask the
   user for: account nicknames, which accounts are `share: true`, the
   projects to put on `allowlist_projects`, and any projects for
   `exclude_projects`. Never set `share: true` or add to the allowlist
   yourself.
3. Exports go in `input/<account>/<source>/`. See the README for how to
   request each one.

## 1. Collect (no model calls)

1. `.venv/bin/python -m collect.collect` on each computer. If it says
   the machine is unknown, add the hostname line it prints to
   `config.yaml` and re-run.
2. `.venv/bin/python -m collect.merge`
3. Tell the user the session count, active hours, coverage dates per
   source, and what was excluded (all printed or in `stats.json`).

## 2. Insights (you are the model for this stage)

1. `.venv/bin/python -m insights.sample`. It writes
   `insights_input.json` and prints what was left out.
2. Read `insights_input.json` and nothing else. Do not open transcripts,
   exports, `collected/`, or `reference/` for card text.
3. Write `cards.json` and `review.json` in the formats below.
4. `.venv/bin/python -m insights.review` and fix anything marked BLOCKED.

Cards to write, each with `id`, `section`, `label`, `headline`, `body`,
and `"status": "pending"`:

| id | What it is |
|---|---|
| `catchphrase` | The user's own words, verbatim, in double quotes |
| `promotion` | An unofficial promotion title |
| `weirdly_good_at` | A specific, slightly odd strength |
| `signature_move` | A habit that shows up again and again |
| `smallest_hill` | A small thing they feel strongly about |
| `biggest_move_1` to `_3` | Up to three things built or shipped, by month |
| `summary` | One line on what got built or shipped this year |

`cards.json`: `{"mode": "<same as insights_input.json>", "cards": [...]}`.
`review.json`: `{"<card id>": {"session_ids": ["<full ids from insights_input.json>"]}}`.

Rules for card text. These are hard rules:

- Short, specific, warm. Build each card on a concrete detail from the
  sample. Headline under about 60 characters, body one or two sentences.
- The catchphrase is copied character for character from a message in
  the sample. Never paraphrase it.
- Nothing about health, family, finances, faith, or HR and personnel
  matters, even if it appears in the sample.
- No customer names. No colleague or other people's names. Nothing
  negative about any person.
- No numbers unless they come from `stats.json`. No comparisons to other
  people, no percentiles.
- The summary leads with what got built or shipped, not hours or counts.
- No em dashes or en dashes.
- If the sample is too thin for a card, leave that card out. Do not pad.

## 3. Review gate (required, never skip)

Show the user every card: its text and the sources that
`insights.review` prints. For each one ask whether to approve, edit, or
drop it, then record the answer:

- `.venv/bin/python -m insights.review --approve <id> ...`
- `.venv/bin/python -m insights.review --edit <id> --headline "..." --body "..."`
- `.venv/bin/python -m insights.review --drop <id> ...`

Never approve a card the user has not seen. If a card names a person,
point that out and get a yes for that name specifically.
`--draft` on the render command makes watermarked previews of pending
cards if the user wants to see them laid out first.

## 4. Render

`.venv/bin/python -m render.render` (add `--theme ledger` or
`--theme signal` to pick one). Only approved cards render. Output is in
`output/<mode>/<theme>/`: one PNG per card, `recap.pdf`, and
`cards-manifest.json`. Tell the user where the files are and remind
them that private-mode cards are watermarked and not for sharing.
