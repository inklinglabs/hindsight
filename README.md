# Hindsight

A year-end recap of your AI usage, as shareable cards. It merges every AI
tool and account you use (Claude Code, Claude chat, ChatGPT, Gemini) into
one recap, with privacy rules built in so it is safe to share at work.

Status: early. The design brief is in `BRIEF.md`. Setup and export
instructions will land here as each stage ships.

## How it works

1. **collect**: one adapter per source reads your local data or export
   and writes the same normalized record. No model calls.
2. **insights**: a model reads a sample of allowlisted content and drafts
   the personality cards. You approve, edit, or drop each one.
3. **render**: HTML templates become 1080x1080 PNG cards and a PDF, in
   two color sets (`day` and `night`).

## Run it with Claude Code

1. Clone this repo and open Claude Code in the folder.
2. Type `/hindsight`, or ask for "my AI year in review".

Claude installs what it needs, asks a few setup questions, collects your
data (all of that stays on your machine; see
[What leaves your machine](#what-leaves-your-machine)), shows you a list of projects to allow, drafts the personality
cards for you to approve, and renders everything. Plan on about ten
minutes. You need Python 3.10 or later. It is built and tested on macOS;
the fonts are bundled, so Linux should render the same. Windows is
untested.

Cards land in `output/share/day/` and `output/share/night/`, each with a
`recap.pdf`.

## Run it by hand

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/playwright install chromium
cp config.example.yaml config.yaml   # then edit accounts and machines

.venv/bin/python -m collect.collect   # on each computer
.venv/bin/python -m collect.projects  # see your projects, then fill in the allowlist
.venv/bin/python -m collect.merge     # writes stats.json
.venv/bin/python -m insights.sample   # writes insights_input.json
# a model drafts cards.json from insights_input.json (see the skill file)
.venv/bin/python -m insights.review   # approve, edit, or drop each card
.venv/bin/python -m render.render     # cards land in output/<mode>/<theme>/
```

The skill file is `.claude/skills/hindsight/SKILL.md`. Add `--private` to
merge, sample and render for a version with every account and project.
Private cards are watermarked.

To merge several computers, copy each one's `collected/<account>-<machine>/`
folder into `collected/` on one machine, then run merge there.

Counting rules are in `METHODOLOGY.md`.

## Getting your exports

All optional. Leave each zip as it is; do not unzip.

- **Claude chat:** on claude.ai, open Settings and use the data export
  option under the privacy settings. You get an email with a manifest of
  download links. Open each link in your browser while signed in and
  save the zips to `input/<account>/claude_chat/`. Some work plans turn
  this export off.
- **ChatGPT:** Settings, Data controls, Export data. Save the zip from
  the email to `input/<account>/chatgpt/`.
- **Gemini:** at takeout.google.com, deselect everything, tick
  "My Activity", limit it to "Gemini Apps", and set the format to JSON.
  The product named "Gemini" in Takeout does not contain your chats.
  Save the zip to `input/<account>/google_takeout/`.

## Sources

| Source | Where it comes from | Status |
|---|---|---|
| Claude Code | Local transcripts in `~/.claude/projects` | Working |
| Claude chat | Account export zips in `input/<account>/claude_chat/` (leave them zipped) | Working |
| Gemini CLI (agy) | Local history in `~/.gemini/antigravity-cli` | Working; skip with `skip_sources` |
| ChatGPT | Account export zip in `input/<account>/chatgpt/` (leave it zipped) | Working |
| Gemini app | Google Takeout zip in `input/<account>/google_takeout/`: choose "My Activity", limit to "Gemini Apps", format JSON | Working |

Claude Code deletes CLI transcripts after 30 days by default. To keep
them, add `"cleanupPeriodDays": 3650` to `~/.claude/settings.json` on
each computer.

## Privacy

Share mode is the default. In share mode:

- Only accounts marked `share: true` in `config.yaml` are included, in
  card text and in totals. New accounts start as `share: false`.
- Only projects on `allowlist_projects` can be named or quoted. The
  rest count toward totals and show as "Other projects".

In every mode, projects on `exclude_projects` never feed card text, and
a keyword filter drops anything touching health, family, finances,
faith, or HR, plus any message that looks like it holds a password or
key. The filter is a backstop. `exclude_projects` and the review step
are the real controls.

### What leaves your machine

**Short answer: nothing, unless you ask for the personality cards. If you
do, a sample of your own messages is sent to Anthropic.**

| Step | Leaves your machine? |
|---|---|
| Collecting your history | No |
| Counting and the stats | No |
| Numbers cards, "Your AI type", cover and share card | No |
| Rendering images and the PDF | No. The render browser runs offline |
| Personality cards (On repeat, job title, top builds and so on) | **Yes** |

Why the personality cards are different: a model has to read some of
what you wrote in order to write about you. When you run this with Claude
Code, that model is Claude, in your own Claude Code session, and anything
Claude reads is sent to Anthropic. It is the same as pasting that text
into Claude Code yourself, under the same account and the same terms.

Exactly what is sent: the contents of `insights_input.json`, and nothing
else. That file holds a sample of messages you typed (cut to 400
characters each) and session titles, taken only from sessions that pass
the rules above. No replies from the AI, no files, no code. Open the
file before the step runs if you want to read every word of it first.

Things to weigh:

- Claude Code and Claude chat messages already went to Anthropic when you
  first typed them, so this is not new exposure for those.
- ChatGPT and Gemini messages have never been to Anthropic. If you
  include those chats in the personality step, this is the first time.
  Leave `insights_include_unprojected` off to keep them counts-only.
- You can skip the step. You still get every numbers card, your AI type
  and the share card, and nothing leaves your machine at all.

The topic filter is a keyword list. It catches a lot and it misses
things. Use `exclude_projects` for anything sensitive, and read every
card before you approve it.

`input/`, `reference/`, `collected/`, `output/`, `config.yaml`,
`stats.json`, `cards.json`, `review.json` and `insights_input.json` are
gitignored.

## License

MIT. See `LICENSE`. The bundled Inter and Inter Tight fonts in
`render/fonts/` are under the SIL Open Font License; their license files
sit beside them.
