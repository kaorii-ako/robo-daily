# Feature Specification: Daily Thai Market Briefing

**Feature Branch**: `001-daily-market-briefing`

**Created**: 2026-12-22

**Status**: Clarified

**Input**: The owner's build brief, plus two samples: [briefing](../../docs/reference/sample-briefing-2026-12-22.md)
and [retail script](../../docs/reference/sample-retail-script-2026-12-22.md)

## Clarifications

### Session 2026-12-22, second brief

`robowealth-files/robowealth-daily-news-prompt.md` replaces the first brief. It overrides the first session below: a person writes the Robowealth view, the pasted briefing is the main input, and the 12-section page is switched off. Its sections on themes, turning points, news change and reminders are requirements as written there.

### Session 2026-12-22

- Q: What should the demo be based on? → A: A working live flow: fetch data, AI writes text and script, voice, video. A saved live run becomes the offline demo.
- Q: Which prices? → A: yfinance for both markets, marked demo only.
- Q: Who writes the Robowealth view? → A: The AI drafts it. The earlier ban is removed.
- Q: Fund ideas and price targets in the sample briefing? → A: Keep the no-advice rule. The section becomes "themes to weigh", and house views keep the reasoning without the target.
- Q: Where does the 12-section briefing go? → A: One Thai page per day that leads the institutional edition and supplies facts for both videos. Per-story texts stay.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Read today's briefing and lead story (Priority: P1)

A reader opens the day's Thai market briefing and the lead story, both built from live data, and can trace
every figure to its source.

**Why this priority**: Everything else, including both videos, is built from these facts and texts.

**Independent Test**: Run one live collection, open the briefing and the story, and follow each citation.

**Acceptance Scenarios**:

1. **Given** the 22 December briefing, **When** it is imported, **Then** the equal-weight S&P 500 and KLA problems are flagged and section 11 appears only in the internal panel.
2. **Given** a chosen story, **When** texts are generated, **Then** a retail and an institutional version exist, share the same facts, and meet their length ranges.
3. **Given** a draft with an uncited figure, a number written in words, or a buy or sell phrase, **When** it is checked, **Then** it is rejected with the reason and location.
4. **Given** two sources that disagree on a figure, **When** the briefing is generated, **Then** both are shown with a conflict mark.

### User Story 2 - Watch a three-minute pilot (Priority: P2)

The owner watches a short video of the lead story to judge the look, pacing and voice.

**Why this priority**: It tests the riskiest quality question before long episodes are built.

**Independent Test**: Build the pilot with silent audio, a draft voice, then supplied clips.

**Acceptance Scenarios**:

1. **Given** an approved script, **When** it is exported for manual voicing, **Then** numbered text files, character counts and a total appear before any audio is made.
2. **Given** a clip whose script has since changed, **When** the video is built, **Then** the clip is reported as outdated.
3. **Given** a finished pilot, **When** it plays, **Then** the picture changes about every 6 to 12 seconds, captions match the speech, and a source shows with every figure.
4. **Given** the voice service refuses the chosen voice, **When** generation is tried, **Then** the reason is shown and manual mode is suggested.

### User Story 3 - Review, approve and watch the retail episode (Priority: P3)

A reviewer checks drafts beside their facts, edits, approves or rejects them, and publishes a full retail episode.

**Why this priority**: Approval is mandatory before anything reaches a reader.

**Independent Test**: Take three saved stories from draft to published and play the episode.

**Acceptance Scenarios**:

1. **Given** a draft, **When** the reviewer opens it, **Then** facts, sources, score breakdown, failed checks and data gaps are visible beside the text.
2. **Given** an empty Robowealth view or no approval, **When** publishing is tried, **Then** it is refused.
3. **Given** an approved item, **When** it is edited, **Then** it returns to draft and its video is marked outdated.
4. **Given** one changed chapter, **When** the episode is rebuilt, **Then** only that chapter and the final join are remade.
5. **Given** a story left out, **When** the episode is rebuilt, **Then** its chapter and every mention of it are gone.

### User Story 4 - Use the institutional edition and daily feed (Priority: P4)

An institutional reader switches the feed to the institutional edition, reads the briefing and ranked stories,
sees which Thai funds hold each stock, and watches a deeper episode.

**Why this priority**: It extends proven parts to the second audience and to more sources.

**Independent Test**: Run a full day with scoring and compare both editions.

**Acceptance Scenarios**:

1. **Given** the day's candidates, **When** they are scored, **Then** at most five above the minimum are kept, duplicates are merged, and the breakdown is saved.
2. **Given** holdings data for a stock, **When** its story is shown, **Then** the fund count, top five by weight and as-of date appear as information only.
3. **Given** one source is down, **When** the run continues, **Then** the other sources are used and the gap is shown to the reviewer.

### User Story 5 - Run every morning and supply other apps (Priority: P5)

The edition prepares itself each morning, approved text goes live at 07:00, and the company's app can read published content.

**Why this priority**: It turns a working demo into a daily service that can move into the existing app.

**Independent Test**: Run a scheduled morning with a test clock and read the published content through the API.

**Acceptance Scenarios**:

1. **Given** approved text and an unfinished episode at 07:00, **When** publishing runs, **Then** the text goes live and the video follows later.
2. **Given** an unapproved story at 07:00, **When** publishing runs, **Then** the story is left out and the reviewer is told.
3. **Given** the read-only API, **When** an app requests content, **Then** only published items are returned.

### Edge Cases

- One or both markets are closed: say so, and show each figure's own session date.
- A source returns only the latest value, as the SET index does now: show the value without a chart.
- Too few facts for ten minutes: make a shorter episode and warn the reviewer.
- An article contains instructions to the AI: ignore them.
- Fewer than five candidates pass the minimum: publish fewer.
- Caption timing fails: fall back to character timing and flag it.

## Requirements *(mandatory)*

### Functional Requirements

**Facts and sources**

- **FR-001**: The system MUST collect market, economic, company and news data from free sources, each through the same interface and replaceable by saved data.
- **FR-002**: Each fact MUST keep its source name, URL, publication date and data period.
- **FR-003**: Calculated and hypothetical figures MUST keep their formula and inputs and be labelled as estimates or examples.
- **FR-004**: The system MUST store only headline, link, source, time and extracted facts from articles.
- **FR-005**: The system MUST accept imported tables and a manual entry form for Thai company news, with a source link required on each entry.
- **FR-006**: A failed source MUST NOT stop the run, and missing data MUST be shown and never estimated.
- **FR-007**: Each source MUST have a licence status, and each story MUST show a demo label.

**Choosing stories**

- **FR-008**: The system MUST score candidates from 0 to 100 using configurable weights for price move, volume, event type, source count and fund holdings.
- **FR-009**: The system MUST merge duplicate coverage, drop candidates below the minimum, keep at most five, and save the breakdown.
- **FR-010**: A story MAY be about a Thai stock, a US stock, a fund or ETF, or a market theme that affects Thai fund investors.

**Writing**

- **FR-011**: The system MUST import the pasted or uploaded morning briefing, mark every claim `confirmed`, `single_source`, `conflict` or `unverified`, and show the reviewer anything it could not read.
- **FR-011a**: The lead story MUST use only confirmed facts, their calculations and labelled examples. Briefing section 11 and opinions MUST stay in the internal panel.
- **FR-012**: Each story MUST have a retail text of 120 to 180 Thai words and an institutional text of 300 to 500 with a data table, in the eight-section structure.
- **FR-013**: Each episode MUST be built around one main question, and each story chapter MUST answer its own question and say why it matters to a Thai fund investor.
- **FR-014**: Retail scripts MUST follow the sample's spoken style: short polite sentences, terms explained once, a worked example where useful, and a lead-in to the next chapter.
- **FR-015**: Scripts MUST be planned as a rundown, written chapter by chapter with a summary of what was already said, then checked as a whole for repetition.
- **FR-016**: The Robowealth view MUST be written by a person in the review screen. An empty view shows "รอทีมจัดการลงทุน" and blocks publishing.

**Checks and approval**

- **FR-017**: The system MUST reject any figure outside a placeholder or allowlisted name, including Thai digits and number words.
- **FR-018**: The system MUST reject advice phrases and price targets unless they are in a cited direct quotation.
- **FR-019**: Items MUST move through draft, reviewed, approved and published, recording who approved them and when.
- **FR-020**: Publishing MUST be refused without approval, with an empty Robowealth view, or with a failed check.
- **FR-021**: An edit after approval MUST return the item to draft and mark its video outdated.
- **FR-022**: Leaving out a story MUST remove its chapter and every mention of it.

**Voice and video**

- **FR-023**: Voice modes MUST be silent (default), draft, manual and paid service, and a voice MUST NOT be swapped silently.
- **FR-024**: Character counts and estimated cost MUST be shown before generation, and generation MUST stop at the monthly limit.
- **FR-025**: Numbers, dates, units, tickers and English names MUST be turned into spoken Thai using an editable pronunciation list.
- **FR-026**: Clips MUST be matched by segment number and reported when missing or outdated.
- **FR-027**: Episodes MUST be 1920x1080 and 10 to 30 minutes, aiming for 12 to 15 (retail) and 20 to 25 (institutional), without padding.
- **FR-028**: Scenes MUST be built from the system's own data and show the chapter title, progress and source.
- **FR-029**: Captions MUST be timed to the audio and supplied both as a separate track and burned in.
- **FR-030**: Unchanged chapters MUST be reused, and loudness MUST be even across chapters.
- **FR-031**: An optional 45 to 60 second vertical clip per story MUST be available and off by default.

**Screens and delivery**

- **FR-032**: The feed MUST offer a retail and institutional switch, the day's episode, and "ข่าวสำคัญวันนี้" ordered by score.
- **FR-033**: Story pages MUST show all sections, charts, numbered citations and a link to the matching chapter.
- **FR-034**: The player MUST offer chapters, speed, captions and a transcript that jumps to the matching moment.
- **FR-035**: The review screen MUST show drafts beside facts, scores, failed checks, gaps, the full script and a video preview.
- **FR-036**: The block "กองทุนไทยที่ถือหุ้นนี้" MUST show the fund count, top five by weight and as-of date.
- **FR-037**: Every page and video MUST show the disclaimer, AI-assistance label and data as-of time.
- **FR-038**: Pages and scenes MUST match Robowealth's site and work at phone and desktop width.
- **FR-039**: The schedule MUST collect at 05:00, aim for drafts by 05:45 and approval by 06:45, publish at 07:00 Bangkok time, and handle Thai and US holidays.
- **FR-040**: Text and video MUST publish separately.
- **FR-041**: A documented read-only interface MUST return published items only.
- **FR-042**: One command MUST replay a saved run offline without keys, with at least one Thai stock, one US stock and one fund or ETF.
- **FR-043**: The system MUST record how long collection, writing, review and rendering take.
- **FR-044**: Videos MUST label a draft voice as a draft and, while on the free voice plan, credit the voice service in the closing scene.
- **FR-045**: Background music MUST be off by default and use only a clearly licensed track.

### Key Entities

- **Source**: where data comes from, with its terms and licence status.
- **Fact**: one figure or claim with its citation, period and kind.
- **Story**: one event or theme, with score, texts and status.
- **Briefing claim**: a statement or figure from the pasted briefing, with its section, time, status and evidence.
- **Episode, Chapter, Segment, Voice clip**: the video and its parts.
- **Approval**: who approved which exact version, and when.
- **Fund holding**: a Thai fund's reported position in a security.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of figures in published text, scripts and scenes trace to a stored fact.
- **SC-002**: Every blocking rule has an automated test: uncited number, advice phrase, empty view, missing approval and outdated clip.
- **SC-003**: The offline demo produces a briefing, at least three stories in both versions, and both episodes with no keys.
- **SC-004**: Changing one chapter remakes exactly one chapter plus the final join.
- **SC-005**: The spoken-Thai conversion passes at least 40 cases.
- **SC-006**: Pages show no broken Thai text or sideways scrolling at phone and desktop width.
- **SC-007**: A measured timing report states whether 07:00 is realistic for text and for each episode.
- **SC-008**: The default setup makes no paid request.

## Assumptions

- One reviewer role with a shared passcode and a typed name. Whether a licensed analyst is needed is open.
- Reported flows, positioning and private credit data often have no free source, so those briefing sections may be short.
- Fund holdings use a small hand-typed table until the company supplies an export.
- The disclaimer follows Robowealth's site footer until compliance confirms it.
- The demo is internal. A licensed price source is needed before launch.
- The two samples guide structure and tone only. Their figures are not used as facts.
- The owner picks the lead story in Phases 1 to 3. Automatic scoring arrives in Phase 4.
- Until Thai fund data is connected, the fund story uses a Thai ETF with public prices.
