# Handoff

**Updated**: 22 December 2026. Phase 1 of the new brief is ready for review, except the Gemini half of the model comparison.

## Run it
```sh
uv sync
uv run rw --date 2026-12-22 collect
uv run rw brief robowealth-files/briefing-2026-12-22.txt
uv run rw --date 2026-12-22 facts --skip-news
uv run rw --date 2026-12-22 write stories
uv run rw serve                 # http://127.0.0.1:8000/preview/2026-12-22
uv run pytest
```
The briefing can also be pasted or uploaded at `/import`. `write stories --replay` rebuilds the pages from saved AI answers, with no key or network. `rw` returns 2 when it finishes with gaps or failed checks. `./run-reader.sh` is needed only for `rw facts` without `--skip-news` and for `rw compare local`.

## Works
- **Importer**: reads the briefing into claims with value, unit, date, time of day, link and section. Unknown headings and uneven tables are shown to the reviewer. Tested on tab and space layouts.
- **Fact checker**: compares each claim with Yahoo, US Treasury, FRED, the Bank of Thailand and hand-found second sources. Both known errors are flagged.
- **Internal panel**: section 11, opinions, targets and support levels appear only under "ภายในเท่านั้น" on `/preview/DATE/check`. They are never stored as facts or sent to the writer.
- **Lead story**: both versions use confirmed facts, calculations and labelled examples only, and must use the figures that answer the main question.
- **Robowealth view**: the AI cannot write it. It shows "รอทีมจัดการลงทุน" and counts as a failed check.
- Prices stop at 08:00 Bangkok on the edition date, and moves are adjusted for dividends and splits.
- 105 tests pass. Pages were checked at 390 and 1440 px.

## Stock pages
- Front page is now stocks. `uv run rw --date DAY stocks` collects prices, headlines, earnings, scores and the backtest into `data/snapshots/DAY/stocks.json`; `src/rw/pages.py` builds the wording from those numbers. The company and adviser pages were removed.
- `config/themes.yaml` holds theme members (top ETF holdings, not every stock). `config/stock_notes.yaml` holds dated causes with sources, written by hand each day; without a note the page says no confirmed cause was found.
- Turning points: `src/rw/turning_point.py`. In the backtest, turned-up signals were higher after 20 days 54% of the time against 59% on ordinary days, so they only describe the chart. Today's members only, so results carry survivorship bias.
- Not built: news tone from negative to positive (shows "ข้อมูลไม่พอ"), alerts, stock video and voice, approval for stock pages. Yahoo returns no headlines for Thai stocks. Yahoo earnings are not checked against filings.
- `uv run rw --date 2026-12-22 export FOLDER` writes the shareable pages and stops if internal content or links are found.
- The site's terms ban unapproved bots and copying its content. Only link to it. Do not read it automatically again without written permission.
- Robowealth's published 2026 themes (China technology, rare earths, mining, energy, defence; Positioning, 16 February 2026) are a starting point for Phase 5. Never use them to fill the Robowealth view.

## Online draft
- Vercel project `robo-daily-draft`: a preview of the stock, theme and bond story pages only, behind a Vercel login. The check page is never uploaded, because it shows section 11.
- Colleagues use a share link that ends on 21 January 2027. The link is a secret, so it is not written here. It can be revoked in Vercel.
- https://robo-daily-draft.vercel.app is public and holds only a blank placeholder. Never use `vercel deploy --prod` for drafts.

- The code lives in a private GitHub repository. `vercel.json` turns off deployments for code branches, because Vercel publishes the production branch publicly. Only the `site` branch (exported pages) deploys, as a locked preview. Run `./publish-draft.sh DAY` to update it; the address and share link stay the same.
- Section 11 of the sample briefing is invented text. The original must never be committed.

## Off or not started
- The AI-written 12-section page is off (`briefing_page` in `config/config.yaml`).
- Not started: the form for writing the view, approval, video, voice, news API choice, scoring, themes, turning points, reminders, scheduler, JSON API, `make demo`. The section 11 leak test must also cover scripts and the API once they exist.

## Updated phases, with a stop after each
1. Done except the Gemini half of the model comparison: importer, fact checker and the 22 December lead story.
2. Video pilot of 3 to 4 minutes from the sample script.
3. Full retail episode, review screen and approval.
4. Institutional episode, live sources, scoring, fund holders, feed.
   - 4b. Big firm views ("มุมมองจากสถาบันใหญ่"), after the live sources. Added to the brief on 22 December, not started.
5. Themes, turning points, backtest, news change, reminders.
6. Scheduler, JSON API, README, demo script.

## Findings
- The briefing gives the SET close as 1,441.74. Yahoo gives 1,451.74, and Friday's 1,441.21 plus the reported 10.53 rise is also 1,451.74. The page marks it as a conflict.
- Friday's 34.17 baht was the day's weakest point, not the close. Yahoo's close is 34.03.
- KLA was down 5.2% at 10:04 in New York and closed down 3.78%.
- The House has since passed the China chip bill, 331 to 0. The briefing was written before that.
- Gemini allows 20 free requests a day for each strong model. Today's were spent by testing. The current drafts come from `gemini-3.5-flash-lite`: correct on the figures, but stiff, and the retail version barely says what happened that day.
- The local model made factual errors in 7 of 10 test stories. See `docs/model-comparison.md`.
- Automatic checks do not catch a wrong company name or an unsupported cause. A person must read every draft.
- A match between the briefing and Yahoo counts as two sources, although both may come from the same exchange feed.
- Chromium fails about 1 page load in 150 on this computer, even on an empty page. Video rendering needs a retry.

## What big firm views will change
- `config/briefing_format.yaml` hides every sentence with a target as opinion. Dated index and economy forecasts need their own route; single-stock targets stay blocked.
- `config/blocked_phrases.yaml` blocks "เป้าดัชนี", and the constitution bans every price target. Both need narrowing.
- Facts have no fields for firm, unit, author, direction, horizon or earlier view, and `licence_status` does not say who may see a source.
- A firm's own page is the primary source for what that firm said, but not for market facts. `config/source_quality.yaml` cannot say that yet.
- The JPMorgan and BofA lines in the 22 December briefing come from other sites. They need the original pages first.

## Not confirmed
- News sites' terms have not been read; several links in `config/sources.yaml` are only home pages.
- SEC Thailand and Bank of Thailand endpoints: their portals refused my requests.
- The Commerce Ministry's site did not respond, so Thai inflation rests on two news reports of its figure.
- The date of the figures on several cited news pages, where the link has no date.
- ElevenLabs v4 credit rate, and whether Bua costs extra.

## Needed from the owner
- Phase 2: Bua voice ID and about 4 minutes of clips.
- Phase 4: `EDGAR_CONTACT_EMAIL` in `.env`, and free SEC Thailand and Bank of Thailand keys.
- Phase 5: labels for 60 headlines, and the list of funds Robowealth sells if available.
