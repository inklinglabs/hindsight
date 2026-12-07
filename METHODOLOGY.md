# Methodology

How every number in a Hindsight recap is counted. This file ships with
the output so anyone reading a card can check the rules behind it.

## Window and time zone

- The recap covers the window set in `config.yaml` (default 2026-01-01
  through 2026-11-30), inclusive.
- All times are converted to the configured time zone (default
  America/Chicago) before any counting. Dates are ISO 8601.
- A session belongs to the window if it started inside it. Messages a
  counted session sent after the window closed are ignored.

## What counts as a session

- A session counts only if it has at least 2 messages typed by the user.
- A user message is something the person typed or a slash command they
  ran. Tool results, system notices, background task notifications, and
  subagent traffic are not user messages.
- The same session can show up twice (two computers, or a local
  transcript plus an account export). Duplicates are matched on session
  id, then on start minute plus a hash of the first user message. The
  fuller copy is kept.

## Active time

- Active time is the sum of gaps between consecutive messages in a
  session, counting only gaps under 5 minutes. Longer gaps are idle time
  and count for nothing.
- "Messages" here means user messages and assistant responses. A long
  run where the assistant keeps working without a pause therefore counts
  as active time even if the person stepped away.

- Some exports record only when the person sent a message, not when the
  reply finished (Gemini's Takeout export is one). For those sources the
  gaps are between the person's own messages, so their active time runs
  low next to sources that record both sides.

## Other measures

- **Busiest day of week, busiest month:** by number of sessions started.
  Ties go to the one with more active time.
- **Longest streak:** the longest run of consecutive calendar days with
  at least one user message.
- **Late night:** user messages sent from 22:00 through 04:59, as a share
  of all user messages.
- **Top projects:** ranked by active time. For Claude Code the project is
  the folder the session ran in.
- **Your AI mix:** each source's share of counted sessions and of active
  time.
- **Shipped:** distinct pull requests linked to counted sessions, and the
  number of repositories they belong to.
- **Most-used tools:** number of tool calls, including calls made by
  subagents. Connector (MCP) tools are grouped by connector.

## Coverage

- Each source declares which fields it can supply. A card renders only
  if every source behind it supplies the fields it needs.
- A missing field is never estimated.
- The first card states how many accounts and tools the recap covers.
  The real first and last dates for each source are in coverage.md,
  which ships beside the cards. Local transcripts may not reach back to
  the start of the window.

## Comparisons

Comparisons are the person against themselves only (month over month,
first half against second half). There are no percentiles and no claims
about other people.

## Privacy modes

- **Share mode (default):** only accounts marked `share: true` are
  included, in card text and in totals. Projects not on the allowlist
  are counted but shown as "Other projects".
- **Private mode (`--private`):** every account, no allowlist. Every
  card carries a "private" watermark.

## Traceability

Every number on a card comes from a field in `stats.json`. The file
`cards-manifest.json`, written next to the images, lists the fields each
card used.
