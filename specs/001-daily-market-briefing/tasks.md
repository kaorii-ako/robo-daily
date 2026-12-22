# Tasks: Daily Thai Market Briefing

**Input**: Design documents from `specs/001-daily-market-briefing/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/

**Tests**: Included, because the owner's brief asks for them.

**Format**: `[ID] [P?] [Story] Description`. `[P]` means it can run alongside its neighbours. Field rules are in data-model.md.

## Second brief, Phase 1

These replace every task below that conflicts with the new brief. Later phases follow HANDOFF.md until their tasks are rewritten at the start of each phase.

- [x] N01 Import a pasted or uploaded briefing in src/rw/brief.py, src/rw/web.py and config/briefing_format.yaml
- [x] N02 Mark each claim by source quality and agreement in src/rw/verify.py and config/source_quality.yaml
- [x] N03 Keep advice and opinions in the internal panel, with leak tests in tests/test_brief.py
- [x] N04 Remove AI writing of the Robowealth view
- [x] N05 Add Thai headline inflation and the official Bank of Thailand meeting date
- [x] N06 Rebuild the lead story from confirmed facts in both versions
- [ ] N07 Compare the local model with a strong Gemini model on 10 stories and let the owner choose

## Phase 1: Setup

- [x] T001 Create the package, dependencies and `rw` command in pyproject.toml and src/rw/cli.py per contracts/cli.md
- [x] T002 [P] Add settings loading and defaults in src/rw/config.py, config/config.yaml and .env.example
- [ ] T003 [P] List sources with terms links and licence status in config/sources.yaml after reading each site's terms
- [x] T004 [P] Measure the three Robowealth pages with Playwright and write static/theme.css
- [x] T005 [P] Bundle IBM Plex Sans Thai Looped and its licence in static/fonts/
- [x] T006 [P] Start HANDOFF.md and OPEN_QUESTIONS.md with the defaults in use

## Phase 2: Foundational

- [x] T007 Create source and snapshot tables in src/rw/db.py per data-model.md `Source.name`, data-model.md `Source.licence_status`, data-model.md `Source.terms_url`, data-model.md `Snapshot.edition_date`
- [x] T008 Create article and fact tables in src/rw/db.py per data-model.md `Article.url`, data-model.md `Article.headline`, data-model.md `Fact.kind`, data-model.md `Fact.value`, data-model.md `Fact.source_url`, data-model.md `Fact.published_at`, data-model.md `Fact.period`, data-model.md `Fact.formula`, data-model.md `Fact.conflict_group`
- [x] T009 Create the shared status and approval records in src/rw/db.py per data-model.md `Item.status`, data-model.md `Approval.actor`, data-model.md `Approval.approved_at`, data-model.md `Approval.content_hash`
- [x] T010 Define the source interface, gap reporting and saved-data source in src/rw/sources/base.py
- [x] T011 Save and replay runs in src/rw/snapshot.py
- [x] T012 Store facts and render exact and spoken "about" formats in src/rw/facts.py
- [x] T013 [P] Define the writer interface with Gemini, local and fixture providers, rate limiting and shape checks in src/rw/llm.py
- [x] T014 [P] Record step timings in src/rw/timing.py

**Checkpoint**: A saved run can be loaded and its facts displayed.

## Phase 3: User Story 1 - Briefing and lead story (P1) 🎯 MVP

**Goal**: A cited Thai briefing and one lead story from live data.

**Independent Test**: Run one live collection, open both pages and follow every citation.

### Tests

- [x] T015 [P] [US1] Test blocking of uncited figures, Thai digits, number words and unknown facts in tests/test_checks_numbers.py
- [x] T016 [P] [US1] Test blocking of advice phrases and price targets, and the cited-quotation exception, in tests/test_checks_phrases.py
- [x] T017 [P] [US1] Test that a failed source leaves a gap and article text is never saved in tests/test_sources.py
- [x] T018 [P] [US1] Test calculated yields, the hedging-cost example and the currency example in tests/test_calc.py

### Implementation

- [x] T019 [P] [US1] Add the yfinance source with session dates and stored index history in src/rw/sources/yfinance.py
- [x] T020 [P] [US1] Add US Treasury yields in src/rw/sources/treasury.py
- [x] T021 [P] [US1] Add FRED series by CSV in src/rw/sources/fred.py
- [x] T022 [P] [US1] Add RSS headlines and links in src/rw/sources/rss.py
- [x] T023 [P] [US1] Add EDGAR filings with an agreed contact in src/rw/sources/edgar.py
- [x] T024 [P] [US1] Add CSV imports per contracts/imports.md in src/rw/sources/csv_import.py
- [x] T025 [US1] Compare local models on Thai and English articles, then extract facts in memory, ignore embedded instructions and verify figures against the article in src/rw/extract.py
- [x] T026 [US1] Calculate moves, spreads, theme returns, worked examples and source conflicts in src/rw/calc.py
- [x] T027 [US1] Create story, text and briefing tables in src/rw/db.py per data-model.md `Story.kind`, data-model.md `Story.rank`, data-model.md `Story.question`, data-model.md `Text.audience`, data-model.md `Text.excerpt`, data-model.md `Text.word_count`, data-model.md `Text.view`, data-model.md `Text.view_origin`, data-model.md `Briefing.edition_date`, data-model.md `Briefing.sections`
- [x] T028 [US1] Write the number, phrase, citation, length and empty-view checks in src/rw/checks.py and config/blocked_phrases.yaml
- [x] T029 [US1] Generate the 12-section Thai briefing with gaps and conflicts in src/rw/write/briefing.py
- [x] T030 [US1] Generate retail and institutional story texts with a labelled AI draft view in src/rw/write/story.py
- [x] T031 [US1] Build the briefing and story pages with charts, citations and labels in src/rw/web.py and templates/
- [x] T032 [US1] Run live end to end, check pages at 390 and 1440 pixels in tests/test_pages.py, and update HANDOFF.md

**Checkpoint**: Stop for the owner's review.

## Phase 4: User Story 2 - Video pilot (P2)

**Goal**: A three-minute video of the lead story in silent, draft and Bua audio.

**Independent Test**: Build all three versions and compare captions, figures and pacing.

### Tests

- [ ] T033 [P] [US2] Test at least 40 spoken-Thai cases in tests/test_speech.py
- [ ] T034 [P] [US2] Test missing and outdated clips, the monthly limit, a refused voice and no paid call by default in tests/test_voice.py

### Implementation

- [ ] T035 [US2] Create episode, chapter, segment and clip tables in src/rw/db.py per data-model.md `Episode.audience`, data-model.md `Episode.question`, data-model.md `Episode.duration_s`, data-model.md `Episode.video_state`, data-model.md `Chapter.kind`, data-model.md `Chapter.content_hash`, data-model.md `Segment.number`, data-model.md `Segment.spoken_text`, data-model.md `Segment.text_hash`, data-model.md `VoiceClip.mode`, data-model.md `VoiceClip.cache_key`, data-model.md `VoiceClip.state`, data-model.md `VoiceClip.caption_timing`
- [ ] T036 [P] [US2] Convert text to spoken Thai in src/rw/speech.py and config/pronunciation.yaml
- [ ] T037 [US2] Write the pilot script in the sample's style in src/rw/write/episode.py
- [ ] T038 [US2] Build silent, draft, manual and paid voice modes with estimates and limits in src/rw/voice.py
- [ ] T039 [P] [US2] Export a 10-line pronunciation test page in src/rw/voice.py and templates/pronunciation.html
- [ ] T040 [US2] Time captions to audio with the flagged fallback in src/rw/align.py
- [ ] T041 [US2] Build the scene types from contracts/writer-output.md in src/rw/video/scenes.py and templates/scenes/
- [ ] T042 [US2] Render stills and short motion with captions, disclaimer, draft-voice label and voice credit in src/rw/video/render.py
- [ ] T043 [US2] Join chapters, even out loudness and support optional licensed music, off by default, in src/rw/video/join.py
- [ ] T044 [US2] Make silent and draft pilots, export text for Bua, then rebuild with the owner's clips from data/voice/ and check frames
- [ ] T045 [US2] Measure caption accuracy and speaking speed on Bua clips, then update config/config.yaml and HANDOFF.md

**Checkpoint**: Stop for the owner's review of look, pacing and voice.

## Phase 5: User Story 3 - Review and retail episode (P3)

**Goal**: Three stories taken from draft to a published retail episode.

**Independent Test**: Approve, edit and rebuild, confirming what is refused and what is reused.

### Tests

- [ ] T046 [P] [US3] Test refusal without approval, with an empty view, with a failed check and after an edit in tests/test_review.py
- [ ] T047 [P] [US3] Test that one changed chapter remakes only that chapter, and that a removed story leaves no mention, in tests/test_rebuild.py

### Implementation

- [ ] T048 [US3] Build status changes, approval and outdated marking in src/rw/review.py
- [ ] T049 [US3] Build the passcode-protected review screen in src/rw/web.py and templates/review.html
- [ ] T050 [P] [US3] Add the Thai company news form with a required SET link in src/rw/web.py and the empty SET SMART stub in src/rw/sources/set_smart.py
- [ ] T051 [US3] Plan and write the full question-led retail episode, then check it for repetition, in src/rw/write/episode.py
- [ ] T052 [US3] Reuse unchanged chapters and drop removed stories in src/rw/video/join.py
- [ ] T053 [P] [US3] Build the player with chapters, speed, captions and linked transcript in templates/episode.html
- [ ] T054 [US3] Produce the retail episode, check frames from every chapter, record render time, and update HANDOFF.md

**Checkpoint**: Stop for the owner's review.

## Phase 6: User Story 4 - Institutional edition and feed (P4)

**Goal**: Both editions, scored stories and fund holdings.

**Independent Test**: Run a full day and compare the two editions.

### Tests

- [ ] T055 [P] [US4] Test scoring, merging, the minimum and the five-story limit in tests/test_score.py
- [ ] T056 [P] [US4] Test the holdings import and its information-only wording in tests/test_holdings.py

### Implementation

- [ ] T057 [US4] Create candidate and holding tables in src/rw/db.py per data-model.md `Candidate.score`, data-model.md `Candidate.breakdown`, data-model.md `FundHolding.weight_pct`, data-model.md `FundHolding.as_of`, data-model.md `FundHolding.source_url`
- [ ] T058 [US4] Score, merge and select stories in src/rw/score.py
- [ ] T059 [P] [US4] Confirm and add SEC Thailand fund data in src/rw/sources/sec_th.py
- [ ] T060 [P] [US4] Confirm and add Bank of Thailand data in src/rw/sources/bot.py, with NESDC and Commerce through CSV
- [ ] T061 [P] [US4] Add the "กองทุนไทยที่ถือหุ้นนี้" block and dated fixture in templates/ and fixtures/fund_holdings.csv
- [ ] T062 [US4] Build the feed and audience switch in src/rw/web.py and templates/feed.html
- [ ] T063 [US4] Write and render the institutional episode in src/rw/write/episode.py, check its frames, and update HANDOFF.md

**Checkpoint**: Stop for the owner's review.

## Phase 7: User Story 5 - Daily running and API (P5)

**Goal**: An unattended morning run and content for other apps.

**Independent Test**: Run a morning with a test clock, then read it through the API.

### Tests

- [ ] T064 [P] [US5] Test that the API returns published items only and matches contracts/api.yaml in tests/test_api.py
- [ ] T065 [P] [US5] Test holidays, late episodes and unapproved stories in tests/test_schedule.py

### Implementation

- [ ] T066 [US5] Build the read-only API in src/rw/api.py
- [ ] T067 [US5] Build the morning timetable, holidays and separate text and video publishing in src/rw/schedule.py
- [ ] T068 [US5] Report whether 07:00 is realistic from measured timings in HANDOFF.md

**Checkpoint**: Stop for the owner's review.

## Phase 8: Polish

- [ ] T069 Save the demo run in fixtures/ and make `make demo` work with networking off, in Makefile
- [ ] T070 [P] Write README.md and a five-minute demo script in docs/demo-script.md
- [ ] T071 [P] Add optional vertical clips, off by default, in src/rw/video/clips.py
- [ ] T072 Run every quickstart.md check and record the results in HANDOFF.md

## Dependencies

- Setup, then Foundational, then the user stories in order.
- US2 needs US1's facts and story. US3 needs US2's video parts. US4 reuses US3's review flow. US5 needs published items.
- Bua clips for T044 come from the owner. T059 and T060 need free keys.

## Parallel Example: User Story 1

T019 to T024 are separate source files and can be built together. T015 to T018 are separate tests.

## Implementation Strategy

User Story 1 is the smallest useful version. Each later phase adds to it and stops for review.
