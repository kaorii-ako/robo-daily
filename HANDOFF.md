# Handoff

**Updated**: 23 December 2026. `group-impact-spec.md` leads. Steps 3A to 6 are built. All real pages are waiting for approval. The visual design is not approved yet. Demo guide: `docs/DEMO.md`. Decisions: `docs/review/decisions.md`. Company questions: `docs/COMPANY-QUESTIONS.md`.

## Run it
```sh
uv sync
uv run rw user NAME --role reviewer   # asks for a password, run it in a normal terminal
uv run rw daily                       # the whole morning: data, facts, stories, prices, claims, trend, pages
uv run rw serve --port 8001           # http://127.0.0.1:8001, login required
uv run rw --date 2026-12-23 demo      # test copy with test approvals in data/demo, replaces the old copy
RW_DATA_DIR=data/demo uv run rw --date 2026-12-23 video   # silent test video from the approved page
RW_DATA_DIR=data/demo uv run rw --date 2026-12-23 voice   # script length and cost, sends nothing
uv run rw amend SLUG "old" "new" "why"  # correct a draft, checked and logged
uv run rw backtest                    # weekly trend test
uv run pytest
```
`rw daily` starts and stops the local reading model itself. It returns 2 when a source or story failed, writes `data/logs/`, and a second start repeats only unfinished steps. It never approves anything.

05:00 schedule, off by default. Turn it on:
```sh
systemctl --user link ~/projects/RoboWealth/deploy/systemd/rw-daily.service ~/projects/RoboWealth/deploy/systemd/rw-daily.timer
systemctl --user enable --now rw-daily.timer
```
Turn it off: `systemctl --user disable --now rw-daily.timer`. The computer must be on. To run while logged out, also use `loginctl enable-linger`.

Single steps: `collect`, `facts`, `stories`, `recheck fixtures/chip-law`, `experts`, `past`.

Approve the event first, then the daily summary, then the group pages. Yahoo's oil and gold rows can be unfinished for hours. On 23 December, Brent for the day before read 90.81 at about 11:30 and 93.90 at 13:26. A 05:00 run would need a second source for these rows.

The older morning briefing pages still work under `/preview/DATE`, for reviewers only:
```sh
uv run rw brief robowealth-files/briefing-2026-12-22.txt
uv run rw --date 2026-12-22 write stories
```
`rw` returns 2 when it finishes with gaps or failed checks. `./run-reader.sh` is needed only for `rw facts` without `--skip-news` and for `rw compare local`.

## Daily summary, groups and experts (step 3)
- `src/rw/daily.py` builds the page from stored facts, events and warnings, with no model call. Settings are under `daily` in `config/config.yaml`.
- The spec allows 3,500 characters, but one A4 sheet holds about 3,300, so the limit is 3,300. A test prints the fullest page and counts the sheets.
- Each event file needs a `daily` block: headline, one line, what happened, why, proof and dates to watch. A story that fails a check is left out, and the reviewer sees why.
- The page can be approved only when each story on it is approved. If a story changes, its daily and group pages go back to draft. This also hides older days that used it.
- `src/rw/group_page.py` builds `/groups/ID`. The fund link stays hidden until `checked_on` is filled in.
- `src/rw/experts.py` checks views. `config/firms.yaml` maps each firm's units to their own pages. Five views are stored, all team only. The BofA Global Research one rests on a press report, so it cannot be cleared.
- Goldman Sachs is not stored, because its original 2027 page was not found.
- Screenshots are in `docs/review/step-3/`.

## Groups and events (steps 1 and 2)
- `config/groups.yaml` holds groups, proxies, benchmarks and fund links, all unapproved by the investment team. `src/rw/groups.py` checks them and calculates coverage and index weights.
- `src/rw/impact_rules.py` is an unchanged copy of the reference file. `src/rw/events.py` prepares its inputs, applies the caps, saves everything and runs the validation codes.
- `fixtures/chip-law/event.yaml` holds the facts, links and Thai text of the chip bill, written by hand from saved official files. No Gemini call was used.
- To record the president's decision, edit `outcome`, `received_on` and `law_on` in that file and run `rw event` again. A failed bill closes the warnings with a reason. A law gets a date for each part.
- The Nasdaq-100 link is hidden until `data/holdings/QQQ.csv` holds Invesco's full holdings list dated 21 December or later. Save it by hand, because Invesco refused the automatic download (error 406).
- A SET close can be typed into `imports/set_close.csv`. The row is refused if the previous close plus the change does not equal the close.
- Facts with no source are blocked from every page. On 22 December that was 136 claims from the pasted briefing. The check page shows only a count of them.
- Login, roles, CSRF tokens, login limits and an audit log are in `src/rw/accounts.py` and `src/rw/web.py`. Approvals are labelled as internal tests.
- To move to a company server, put it behind an HTTPS proxy, set `RW_DATA_DIR`, and add the address to `hosts` in `config/config.yaml`.
- Old databases are kept as `data/rw-before-*.sqlite`.
- The first screenshots and the daily summary sketch are in `docs/review/step-2/`.
- Not built yet: claims and the track record (tables only), and the model check for E301 and E302. Until it exists, every approval form reminds the reviewer to read each line.

## Works
- **Importer**: reads the briefing into claims with value, unit, date, time of day, link and section. Unknown headings and uneven tables are shown to the reviewer. Tested on tab and space layouts.
- **Fact checker**: compares each claim with Yahoo, US Treasury, FRED, the Bank of Thailand and hand-found second sources. Both known errors are flagged.
- **Internal panel**: section 11, opinions, targets and support levels appear only under "ภายในเท่านั้น" on `/preview/DATE/check`. They are never stored as facts or sent to the writer.
- **Lead story**: both versions use confirmed facts, calculations and labelled examples only, and must use the figures that answer the main question.
- **Robowealth view**: the AI cannot write it. It is hidden when empty.
- Prices stop at 08:00 Bangkok on the edition date, and moves are adjusted for dividends and splits.

## Online
- https://robo-daily-draft.vercel.app is public with no login. The owner asked for this on 23 December. It is a read-only copy of the demo pages: no review tools, forms or database, and it asks search engines not to list it.
- To update it: `RW_DATA_DIR=data/demo uv run rw --date DATE site`, copy `.vercel/project.json` into `data/demo/site/.vercel/`, then run `vercel deploy --prod` inside `data/demo/site`. It never updates by itself. Never run that command from the project folder.
- The site has the voiced video at `/video`. Make the public cut first: `RW_DATA_DIR=data/demo uv run rw --date DATE video --voice clips --public`. It ends before the sentence about approval. The free ElevenLabs plan is non-commercial only.
- Only published items are copied. A link to anything unpublished stops the build.
- Two older drafts remain on Vercel behind the owner's login. `vercel.json` turns off automatic deployments, so a Git push does not change the site.
- The demo copy was approved by a test account. The company has not reviewed it.
- Robowealth's terms ban unapproved bots and copying its content. Only link to it, and never read it automatically.
- Section 11 of the sample briefing is invented text. The original must never be committed.

## Off or not started
- The AI-written 12-section page is off (`briefing_page` in `config/config.yaml`).
- Built but off: ElevenLabs voice (no request was ever sent) and the 05:00 schedule.
- Voiced video: clips made by hand on the ElevenLabs website, see `docs/VOICE-CLIPS.md`. The automatic API route still stops before it builds a video.
- Not started: news API choice, take-down button, model check for advice wording (E301, E302).

## Next
The owner reviews the pages and design, then takes `docs/COMPANY-QUESTIONS.md` to the company.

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

## Limits of expert views
- Summaries hold no numbers, so index and economy forecasts are not shown yet. `config/blocked_phrases.yaml` also blocks "เป้าดัชนี".
- Whether two forecasts measure the same thing is still judged by a person.

## Not confirmed
- News sites' terms have not been read; several links in `config/sources.yaml` are only home pages.
- SEC Thailand and Bank of Thailand endpoints: their portals refused my requests.
- The Commerce Ministry's site did not respond, so Thai inflation rests on two news reports of its figure.
- The date of the figures on several cited news pages, where the link has no date.
- Whether the Bua voice costs extra. The listed v4 API price is US$0.08 for 1,000 characters.

## Needed from the owner
- A login made with `rw user`, then review of the real pages, the design and the video.
- `data/holdings/QQQ.csv`, dated 21 December or later.
- ASML's Q3 figures checked against its own 6-K. They come from three press reports.
- Fund links opened by hand, with the date written in `checked_on`.
- `EDGAR_CONTACT_EMAIL` in `.env` for automatic filings.
- Later: Bua voice ID and clips, free SEC Thailand and Bank of Thailand keys.
