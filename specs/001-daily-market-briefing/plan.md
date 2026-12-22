# Implementation Plan: Daily Thai Market Briefing

**Branch**: `001-daily-market-briefing` | **Date**: 2026-12-22 | **Spec**: [spec.md](./spec.md)

## Summary

A Python command-line pipeline collects free market data into a fact store. A model writes Thai text and
scripts that refer to facts by placeholder, and code checks them and fills in the values. After approval,
the pipeline makes voice clips and renders chapters to video. A small web app shows the feed, briefing,
stories, player and review screen, with a separate read-only API.

## Technical Context

**Language/Version**: Python 3.12, managed with uv

**Primary Dependencies**: FastAPI, Jinja2, SQLAlchemy, Pydantic, httpx, yfinance, feedparser, PyThaiNLP, Playwright, faster-whisper, vachanatts; ffmpeg on the system

**Storage**: SQLite, with snapshots, clips and rendered chapters as files under `data/`

**Testing**: pytest, with Playwright for page checks

**Target Platform**: Linux machine with an 8 GB GPU; everything must also run on CPU

**Project Type**: Command-line pipeline and web service in one package

**Performance Goals**: Drafts within 45 minutes of the 05:00 collection; episode render time is measured in Phase 3 before a target is set

**Constraints**: Free tiers only, offline replay, no paid request by default

**Scale/Scope**: One edition a day, up to 5 stories, 1 briefing, 2 episodes, about 6 screens

## Constitution Check

| Principle | How the design meets it | Result |
|---|---|---|
| I. Stored facts | Placeholders, number checks, code-calculated figures | Pass |
| II. No advice | Phrase check on every text, script and scene label | Pass |
| III. Named approval | Approval stores a hash of the approved content | Pass |
| IV. Respect sources | Articles are read by a local model in memory; only facts are saved | Pass |
| V. No spending | Silent voice by default; paid mode needs approval and passes a limit check | Pass |
| VI. Repeatable | Snapshots and per-chapter hashes | Pass |
| VII. Simple | One package, no queue, vector database or containers | Pass |

Re-checked after design: still passes. yfinance's personal-use terms are accepted by the owner for the
demo, shown as `demo_only`, and listed in `OPEN_QUESTIONS.md`.

## Project Structure

### Documentation (this feature)

```text
specs/001-daily-market-briefing/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── api.yaml
│   ├── cli.md
│   ├── imports.md
│   └── writer-output.md
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
config/            config.yaml, sources.yaml, pronunciation.yaml, blocked_phrases.yaml
src/rw/
├── cli.py  config.py  db.py  snapshot.py  schedule.py  timing.py
├── sources/       base.py, one file per source, csv_import.py, set_smart.py
├── facts.py       fact storage, display and spoken formats
├── calc.py        calculated figures and worked examples
├── extract.py     article to facts, using the local model
├── score.py       scoring, merging and selection
├── llm.py         Gemini, Ollama and fixture providers
├── write/         briefing.py, story.py, episode.py, prompts/
├── checks.py      all blocking rules
├── review.py      status changes and approval
├── speech.py      spoken-Thai conversion
├── voice.py       four voice modes, clip matching, limits
├── align.py       caption timing
├── video/         scenes.py, render.py, join.py
├── web.py         reader and review pages
└── api.py         read-only API, mounted separately
templates/  static/ (theme.css, fonts/)  fixtures/  tests/
data/              generated, not committed
```

**Structure Decision**: One package, because each step shares the same facts and database. `api.py` never
imports `web.py`, so it can move into the company's app alone.

## Delivery Phases

1. Facts, live collection, Thai briefing and lead story (User Story 1).
2. Three-minute pilot (User Story 2).
3. Review screen and retail episode (User Story 3).
4. Institutional episode, scoring, Thai funds and feed (User Story 4).
5. Schedule, API, documents and optional vertical clips (User Story 5).

Work stops after each phase for review. The briefing moved from Phase 4 to Phase 1, because both videos
draw on its facts.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| Two writing models | Gemini writes from facts; a local model reads articles | Sending article text to Gemini's free tier would give it to a service that trains on it |
