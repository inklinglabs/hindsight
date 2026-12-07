# CLAUDE.md

This file provides guidance to Claude Code when working with code in this
repository.

## What this is

Hindsight: a year-end recap of your AI usage as shareable cards.

To make a recap, use the skill in `.claude/skills/hindsight/SKILL.md`
(`/hindsight`). The notes below are for working on the code itself.

## Standards

This repo follows the Inkling Labs standards
(github.com/inklinglabs/inkling-labs-dev-standards, STANDARDS.md). The short version:

- Work on `dev` or a feature branch. PRs into `dev` are fine.
- Never push to `main`, merge into `main`, or push tags. Matt does those.
- Never print or store secret values.
- No em dashes in any prose, docs, or card copy.

## Commands

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/playwright install chromium
.venv/bin/python -m tests.test_metrics   # counting and privacy rule checks
.venv/bin/python -m collect.collect      # read local history and exports
.venv/bin/python -m collect.merge        # write stats.json (add --private for everything)
.venv/bin/python -m render.render        # write cards to output/<mode>/<theme>/
```

## Architecture

Three stages, kept separate:

- `collect/`: one adapter per source in `collect/adapters/`, each emitting
  the same content-free record (`RECORD_KEYS` in `collect/common.py`).
  `merge.py` applies the counting rules and writes `stats.json`. No model
  calls and no network.
- `insights/`: `sample.py` writes `insights_input.json`, the only content
  a model may read. `review.py` is the approval gate. `rules.py` holds
  the topic and credential filters.
- `render/`: `render.py` builds every card from `stats.json` and approved
  `cards.json` entries. Styles are in `render/themes/base.css`, fonts in
  `render/fonts/`.

Rules that must hold:

- Every number on a card traces to a field in `stats.json`. Never
  estimate a field a source cannot supply; declare it unsupported.
- Adding a source means adding one adapter. Inspect a real export and
  document its structure in the adapter docstring before parsing it.
- Share mode is the default. Private data (`input/`, `collected/`,
  `output/`, `config.yaml`, `stats.json`, `cards.json`, `review.json`,
  `insights_input.json`) is gitignored and never committed.
- Changes to counting rules or personas go in `METHODOLOGY.md` too.
