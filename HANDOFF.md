# Handoff

**Updated**: 22 December 2026. The brief changed on this date. Work is paused until the owner approves the updated plan.

## Run it
```sh
uv sync
./run-reader.sh                 # local reading model, separate terminal, this computer only
uv run rw collect
uv run rw facts
uv run rw write briefing
uv run rw write stories
uv run rw serve                 # http://127.0.0.1:8000
uv run pytest
```
`rw write ... --replay` rebuilds the pages from saved AI answers, with no key or network. `rw` returns 2 when it finishes with gaps or failed checks.

## The brief changed
`robowealth-files/robowealth-daily-news-prompt.md` replaces the first brief and every earlier decision that conflicts with it. The code below was built for the old brief. The files in `specs/` and the constitution still describe the old brief.

### Built and still usable
- Fact store with sources, periods, formulas and placeholders; calculations, including the hedging and currency examples.
- Sources: Yahoo Finance, US Treasury, FRED, RSS, two CSV files. EDGAR is written but untested.
- Local article reader that never stores article text and drops figures that do not match the article.
- Writing layer: Gemini, local model and saved answers, with correction rounds.
- Checks: uncited figures, number words, advice wording, wrong direction, misplaced values, length, empty view.
- Draft story pages in the Robowealth style, chart, citations, bundled Thai font. 66 tests pass.

### Must change
- The AI must stop writing the Robowealth view. An empty view shows "รอทีมจัดการลงทุน".
- The pasted briefing becomes the main input: importer, status per fact, two-source rule, list of weak sources.
- Every figure needs its own as-of time on screen. Today's table mixes US closes of 21 December with Asian closes of 22 December without saying so.
- Relevance tags, a disclosure when a story is about the maker of the AI model, and the new episode rules.
- Specs, constitution and tasks must be rewritten to match.

### To switch off
- The AI-written 12-section briefing page, including "ธีมที่ควรชั่งน้ำหนัก". The new brief does not ask for it. The code stays, unused.

### Not started
- Importer, fact status, internal-only panel, model comparison on 10 stories, news API choice, review and approval, video, voice, scoring, themes, turning points, backtest, news change, reminders, scheduler, JSON API, `make demo`.

## Updated phases, with a stop after each
1. Importer and fact checker, model comparison, then the 22 December lead story end to end.
2. Video pilot of 3 to 4 minutes from the sample script.
3. Full retail episode, review screen and approval.
4. Institutional episode, live sources, scoring, fund holders, feed.
5. Themes, turning points, backtest, news change, reminders.
6. Scheduler, JSON API, README, demo script.

## Findings
- The briefing gives the SET close as 1,441.74, up 0.73%. Yahoo gives 1,451.74, and Kaohoon's 22 December midday report (1,453.90, up 2.16) implies the same. The importer must flag this as a conflict.
- Gemini's free tier allows 20 requests a day for each strong model. Today's are spent. `gemini-3.5-flash-lite` wrote the current drafts, and its Thai is weaker.
- The institutional draft still fails two checks: 298 words instead of 300, and one misplaced figure. The briefing draft fails one.
- A cited cause is checked for having a news source, not for whether that source supports the sentence.
- Yahoo gives only the latest close for SET Index and SET50, so they have no history for charts or signals.
- Chromium fails about 1 page load in 150 on this computer, even on an empty page. Video rendering needs a retry.
- The installed Ollama lacks its runner program, so `run-reader.sh` uses the `llama-server` and Qwen3.5-9B already here.

## Not confirmed
- News sites' terms have not been read; several links in `config/sources.yaml` are only home pages.
- SEC Thailand and Bank of Thailand endpoints: their portals refused my requests.
- The date of the BOT meeting comes from a news site, not from the BOT.
- ElevenLabs v4 credit rate, and whether Bua costs extra.

## Needed from the owner
- Phase 2: Bua voice ID and about 4 minutes of clips.
- Phase 4: `EDGAR_CONTACT_EMAIL` in `.env`, and free SEC Thailand and Bank of Thailand keys.
- Phase 5: labels for 60 headlines, and the list of funds Robowealth sells if available.
