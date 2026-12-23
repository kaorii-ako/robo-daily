# What the company must decide before real customers can use this

This is a working prototype for internal demonstration. Nothing in it has been approved by the company, its compliance team or a licensed analyst. Each row gives what the prototype does now and what stays blocked until someone decides.

## 1. Law and approval
| Question | Who decides | What the prototype does now | Blocked until decided |
|---|---|---|---|
| May customers see forward-looking views and warnings about groups of assets? Is this investment advice under Thai rules? | Compliance, legal | Internal only, behind a login | Any customer use |
| Who must approve each page, and does that person need a licence? | Compliance | One reviewer, labelled "ทดสอบการอนุมัติ ใช้ภายในเท่านั้น" | Any customer use |
| Is the risk notice worded correctly, and is the AI label enough? | Compliance | Text based on the public site footer | Any customer use |
| May we show outside firms' views (Morgan Stanley, Merrill, Vanguard) in our own words with a link? | Legal | Shown on internal pages only | Expert section for customers |
| Who may take down or correct a published page, and how fast? | Compliance, operations | Pages are frozen. A corrected version needs a new approval. There is no take-down button | Live operation |
| How long must pages, approvals and results be kept? | Compliance | Kept forever, cannot be edited | Records policy |

## 2. Data licences
| Question | What the prototype does now |
|---|---|
| Which licensed market data can we use? | Free sources marked "demo only": FRED, US Treasury, ECB, InfoQuest closing reports, Yahoo Finance |
| May we use news from InfoQuest, Kaohoon, CNBC, Business Recorder, Free Malaysia Today and others commercially? | Headline, link, time and extracted facts only. No article text is stored |
| Can the company supply its own list of funds with their holdings? | No fund names or weights are shown, only groups |
| Is Yahoo Finance history acceptable for checking past results? | Used for past events, trend and claim checks. One wrong price was found and removed |

## 3. Investment judgement
| Question | Value now | Status |
|---|---|---|
| Which groups and funds should be covered? | Groups in `config/groups.yaml` | Not approved |
| Which benchmark for each group? | ACWI for equity groups, none for bonds, oil and gold | Not approved |
| How much company data is enough to call an effect "measured"? | 60% of the group's weight | Starting value |
| What score makes a main story? | 65 of 100, with fixed scores for each topic in `config/story_topics.yaml` | Starting value |
| When may an index warning go above "ติดตาม"? | Never, until a minimum effect is set | Waiting |
| Who writes "มุมมองของ Robowealth" each morning? | Empty and hidden | Waiting |
| Should the group price trend be kept? It failed its backtest | Team only | Suggest removing it or testing another method |

## 4. Running it
| Question | What the prototype does now |
|---|---|
| Which company server runs the 05:00 job? | None. It runs by hand on one computer. A schedule is prepared and switched off |
| Who reviews between 05:15 and 07:00, and who covers holidays? | Not decided |
| Which writing model may be used, and under what contract? | Gemini free tier. Google may use free-tier content to improve its products, so only checked public facts are sent. A paid tier has different terms and avoids the daily limit |
| May a local model read the news on a company computer? | Qwen3.5-9B runs on the demo computer's graphics card |
| How should staff sign in? | Separate local accounts. A real system should use the company's sign-in |
| Who checks results at 26 and 52 weeks, and will wrong results be shown to customers? | The page shows wrong and right results in the same way, team only |

## 5. Video and voice
| Question | What the prototype does now |
|---|---|
| Is the ElevenLabs voice allowed for commercial use, and who pays? | Off. The free plan is for non-commercial use |
| Who approves the script and the finished video? | Waiting for approval. Test videos carry "ตัวอย่างทดสอบ" |
| May the company logo be used? | The name is set in plain text |
