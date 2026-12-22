# Research: Daily Thai Market Briefing

Checked on 22 December 2026. "Tested" means I called it from this machine. "Docs" means I read the
provider's page. Anything else is marked unconfirmed.

## Data sources

| Need | Decision | Status |
|---|---|---|
| Prices, indices, FX, commodities, ETFs | yfinance | Tested. Personal use only, unofficial |
| US Treasury yields | Treasury daily yield curve XML | Tested, no key |
| US macro, real yields, credit spreads, Fed target | FRED CSV download | Tested, no key. Each series' copyright needs checking |
| US filings | SEC EDGAR | Refused my anonymous requests (403). It asks for a contact in the request |
| US jobs and inflation | FRED copies of BLS series | The BLS feed refused my request (403) |
| Thai funds | SEC Thailand V2 | Route list comes from a third-party client. The portal refused me, so unconfirmed |
| Thai rates and baht | Bank of Thailand API | Portal refused me, so unconfirmed. Baht falls back to yfinance |
| News | RSS: Kaohoon International, InfoQuest, Prachachat, CNBC, Business Recorder, Investrade, Fed, ECB, BoJ | Tested. Each site's terms still need reading |
| Thai company news | Manual form with SET link | SET SMART stays an empty stub |

**yfinance coverage tested:** US, Europe, Nikkei, KOSPI, Taiwan, Hang Seng, India, Indonesia, Malaysia,
Singapore, Brazil, Mexico, US sector ETFs, theme ETFs, dollar index, yen, Brent, silver, copper and
Bitcoin all returned history. SET, SET50, CSI 300, ChiNext, VN-Index, the Philippines and Saudi Arabia
returned only one day. The VNM ETF does not stand in for VN-Index unless labelled.

**Alternatives considered:** Twelve Data's free plan is for evaluating the API only. EODHD's personal plan
forbids display.

## What free data can fill in the briefing

| Section | Coverage |
|---|---|
| 1 What moved markets, 6 Single names | News facts plus prices |
| 2 Regions | Good. Some indices have only the latest day until we store history |
| 3 Thailand | SET level and baht. Turnover and foreign flow only when a news source reports them |
| 4 Macro and rates | Good |
| 5 Sectors and themes | Good. "Since the last Fed decision" is calculated from ETF history |
| 7 Commodities, FX, crypto | Good |
| 8 Credit and private markets | Spreads are good. Private credit only from news |
| 9 Flows and house views | Weak. Only when a news source reports them |
| 10 Calendar | Central bank dates and official release schedules. Consensus figures have no confirmed free source |
| 11 Themes to weigh, 12 One thing to think about | Written from the facts above |

A section with no facts says "ไม่พบข้อมูล" rather than being filled.

## Writing model

- **Decision**: `gemini-3.8-flash` writes. A local model reads articles through `llama-server`. If Gemini's main model is busy, the next free Gemini model is used and its name is stored with the text.
- **Rationale**: It is Google's current Flash model and has a free tier (docs). Free-tier content is used to improve Google's products and may be read by people, so it receives facts only. Limits are shown per account in AI Studio. The key holder must be 18 or older.
- **Rejected**: Google Search grounding. Its terms forbid storing results or using them to collect facts.
- **Chosen in Phase 1**: `Qwen3.5-9B-Q4_K_M`, already on the owner's machine, run by an existing `llama-server` because the installed Ollama lacks its runner program. It was checked by hand on Thai and English articles, not against a scored test set. Code drops any claim or figure whose quote, number, unit or direction does not match the article. It was poor at choosing headlines, so a fixed quota per market topic does that.

## Voice

- **ElevenLabs** (docs): send `model_id` `eleven_v4`, `language_code` `th`, `output_format` `mp3_44100_128`, and `voice_settings` with `stability` 0.5, `similarity_boost` 0.75 and `clone_strength` 0. The dialogue endpoint calls similarity `similarity`. v4 has no SSML, style or speed. Set `apply_text_normalization` to `off`, because we convert the text ourselves.
- **Endpoint**: the changelog says the text-to-speech endpoints accept v4, while the overview points to the dialogue API. Use text-to-speech first and confirm with one call when a paid key exists.
- **Limit**: "Voice Library voices are not available via the API to free tier users." Manual mode is the real route on the free plan. `clone_strength` only affects professional clones.
- **Unconfirmed**: v4 credits per character, and whether Bua has a credit multiplier.
- **Draft voice**: VachanaTTS `th_f_1`. MIT licence, offline, 110 characters became 7.7 seconds of audio (tested). It needs `requests` installed separately. Its training data is not described. Meta's MMS Thai voice is non-commercial.
- **Length estimate**: about 14 characters a second from that one sample, so 13 minutes is about 11,000 characters. Correct this with real Bua clips.

## Caption timing

- **Decision**: faster-whisper word times matched to the known script, tested in Phase 2.
- **Rationale**: It runs locally and covers Thai.
- **Fallback**: character-count timing, flagged to the reviewer.

## Look and feel

- The site's stylesheets name Graphik Thai Loop, a commercial font. Use IBM Plex Sans Thai Looped (open licence); the site itself falls back to IBM Plex Sans Thai.
- Exact computed colours, radii and spacing are read with Playwright at the start of Phase 1. The site's robots file allows the three pages.
- `/stocks/th/ptt` showed 516 funds holding PTT. The fixture must copy its date as shown.

## Lessons from the two samples

- Open with the reader's question, then answer it in steps.
- Explain with a worked example. Code calculates these, so `calc.py` holds templates such as the hedging-cost and currency round-trip examples.
- Speech uses rounded figures, so each fact needs an exact and a spoken "about" format.
- Show conflicts and gaps openly, as the briefing sample does.
- Some sample figures rest on weak sources. The samples guide structure and tone, never facts.
