# Claude Hindsight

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
3. **render**: HTML templates become 1080x1080 PNG cards and a PDF.

## Run it (work in progress)

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/playwright install chromium
cp config.example.yaml config.yaml   # then edit accounts and machines

.venv/bin/python -m collect.collect  # on each computer
.venv/bin/python -m collect.merge    # share mode; add --private for everything
.venv/bin/python -m render.render    # cards land in output/<mode>/<theme>/
```

To merge several computers, copy each one's `collected/<account>-<machine>/`
folder into `collected/` on one machine, then run merge there.

Counting rules are in `METHODOLOGY.md`.

## Privacy

`input/`, `reference/`, `collected/`, `output/`, `config.yaml`, `stats.json`, `cards.json`, and the
review file are gitignored and never leave your machine through this repo.

## License

MIT. See `LICENSE`.
