# Handoff

**Updated**: 23 December 2026. `group-impact-spec.md` (version 1.1) now leads. Its steps 1 and 2 are built and wait for the owner's review. Do not start step 3 or the daily summary page before that.

## Run it
```sh
uv sync
uv run rw migrate                    # once, only for a database made before 23 December
uv run rw user NAME --role reviewer  # asks for a password, run it in a normal terminal
uv run rw event fixtures/chip-law    # saves the chip bill and prints the inputs of every link
uv run rw serve                      # http://127.0.0.1:8000, login required
uv run pytest
```
The older morning briefing pages still work under `/preview/DATE`, for reviewers only:
```sh
uv run rw --date 2026-12-22 collect
uv run rw brief robowealth-files/briefing-2026-12-22.txt
uv run rw --date 2026-12-22 facts --skip-news
uv run rw --date 2026-12-22 write stories
```
`rw` returns 2 when it finishes with gaps or failed checks. `./run-reader.sh` is needed only for `rw facts` without `--skip-news` and for `rw compare local`.

## Groups and events (steps 1 and 2)
- `config/groups.yaml` holds groups, proxies, benchmarks and fund links, all unapproved by the investment team. `src/rw/groups.py` checks them and calculates coverage and index weights.
- `src/rw/impact_rules.py` is an unchanged copy of the reference file. `src/rw/events.py` prepares its inputs, applies the caps, saves everything and runs the validation codes.
- `fixtures/chip-law/event.yaml` holds the facts, links and Thai text of the chip bill, written by hand from saved official files. No Gemini call was used.
- To record the president's decision, edit `outcome`, `received_on` and `law_on` in that file and run `rw event` again. A failed bill closes the warnings with a reason. A law gets a date for each part.
- The Nasdaq-100 link is hidden until QQQ weights dated 21 December or later are in `weights.csv`. Invesco's file could not be downloaded automatically (error 406), so save it by hand.
- Login, roles, CSRF tokens, login limits and an audit log are in `src/rw/accounts.py` and `src/rw/web.py`. Approvals are labelled as internal tests.
- To move to a company server, put it behind an HTTPS proxy, set `RW_DATA_DIR`, and add the address to `hosts` in `config/config.yaml`.
- The old database is kept as `data/rw-before-v2-*.sqlite`.
- Screenshots and the daily summary sketch are in `docs/review/step-2/`.
- Not built yet: claims and the track record (tables only), expert views (table only), group pages, the model check for E301 and E302, and a form for the Robowealth view.

## Works
- **Importer**: reads the briefing into claims with value, unit, date, time of day, link and section. Unknown headings and uneven tables are shown to the reviewer. Tested on tab and space layouts.
- **Fact checker**: compares each claim with Yahoo, US Treasury, FRED, the Bank of Thailand and hand-found second sources. Both known errors are flagged.
- **Internal panel**: section 11, opinions, targets and support levels appear only under "ภายในเท่านั้น" on `/preview/DATE/check`. They are never stored as facts or sent to the writer.
- **Lead story**: both versions use confirmed facts, calculations and labelled examples only, and must use the figures that answer the main question.
- **Robowealth view**: the AI cannot write it. It is hidden when empty.
- Prices stop at 08:00 Bangkok on the edition date, and moves are adjusted for dividends and splits.

## Online
- Nothing new is online, and no share links work. The stock version was taken down on 23 December and stays in Git (commit `5cf5db1` and the `site` branch).
- Two older drafts of the first company page remain on Vercel behind the owner's login. https://robo-daily-draft.vercel.app is public and shows only "Private draft."
- The Vercel plan is Hobby. It can require a login, but only the account owner can pass it, so colleagues cannot be let in without a share link. Upload nothing until that changes.
- `vercel.json` turns off automatic deployments. Never use `vercel deploy --prod` for drafts.
- Robowealth's terms ban unapproved bots and copying its content. Only link to it, and never read it automatically.
- Section 11 of the sample briefing is invented text. The original must never be committed.

## Off or not started
- The AI-written 12-section page is off (`briefing_page` in `config/config.yaml`).
- Not started: the form for writing the view, video, voice, news API choice, scheduler, JSON API, `make demo`. The section 11 leak test must also cover scripts and the API once they exist.

## Next
Follow the build order in section 19 of `group-impact-spec.md`. The video and voice work moves to its step 5.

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
- Review of steps 1 and 2, and a login made with `rw user`.
- A QQQ holdings file dated 21 December or later.
- Fund links opened by hand, with the date written in `checked_on`.
- `EDGAR_CONTACT_EMAIL` in `.env` for automatic filings.
- Later: Bua voice ID and clips, free SEC Thailand and Bank of Thailand keys.
