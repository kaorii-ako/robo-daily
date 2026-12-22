# Handoff

**Updated**: 22 December 2026. **Phase**: 0 (planning) finished. No product code exists yet.

## Works
- Specification, plan, research, data model, contracts and 72 tasks in `specs/001-daily-market-briefing/`.
- Tested by hand from this machine: yfinance, US Treasury, FRED, nine news feeds and the VachanaTTS draft voice.

## Mocked
- Nothing yet.

## Decisions
- The offline demo is a saved live run.
- The AI drafts the Robowealth view, labelled as a draft until a named person approves it.
- No advice wording or price targets anywhere, including the briefing's themes section.
- One Thai 12-section briefing a day, built in Phase 1.
- Gemini receives facts only. A local model reads articles.
- Google Search grounding is not used, because its terms forbid storing results.

## Not confirmed
- SEC Thailand and Bank of Thailand endpoints: their portals refused my requests.
- SEC EDGAR access: needs an agreed contact email.
- ElevenLabs v4 credit rate, and whether Bua costs extra.
- Caption timing accuracy for Thai.
- Terms of each news site.
