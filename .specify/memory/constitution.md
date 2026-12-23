# Robowealth Daily Market Briefing Constitution

## Core Principles

### I. Every Figure Is a Stored Fact

Every number, date and factual claim shown or spoken MUST come from a stored fact with a source name,
URL, publication date and data period. The writing model MUST refer to facts by placeholder and MUST NOT
write figures itself, whether as digits, Thai digits or number words. Calculated and hypothetical figures
MUST be produced by code, keep their formula and inputs, and be labelled as estimates or examples.
Missing data MUST be shown as missing and never estimated. A figure in the cold open, the lead story or on a
number card needs one primary source or two independent sources. Every figure carries its own as-of time.

Rationale: one wrong or untraceable number destroys trust in a financial product.

### II. Inform, Never Advise

No output may contain a buy, sell or hold call, a price target, allocation advice or a promise of return.
This includes the Robowealth view, the themes section and house views. Blocked phrases are allowed only
inside a direct quotation with a citation. Fund names appear as information, never as suggestions.
Advice and opinions in the morning briefing stay in the reviewer's internal panel and MUST NOT reach a page,
script or API response.

Rationale: the reader decides, and advice is a regulated activity.

### III. A Named Person Approves

Nothing publishes without a recorded approval by a named person. The Robowealth view MUST be
written by a person on the management team. The AI MUST NOT write, guess or complete it, and an empty view
is hidden. Any edit after approval MUST return the item to draft and mark dependent video as outdated.

### IV. Respect Sources

Only headline, link, source, time and extracted facts may be stored from news articles. Article text MUST be
treated as untrusted data, MUST NOT be stored, and MUST NOT be sent to a service that trains on it. News
photos and customer data MUST NOT be used. Every source MUST carry a licence status, starting at
`demo_only`.

### V. No Spending by Default

The default setup MUST be unable to spend money. Paid voice generation requires an explicit mode change,
an approved script, a shown character count and a configured monthly limit. Voices MUST NOT be swapped
silently.

### VI. Repeatable and Partial

Every run MUST be saved as a snapshot that can be replayed offline without keys. One failing source MUST NOT
stop a run, and the gap MUST be shown to the reviewer. Changing one chapter MUST rebuild only that chapter
and the final join.

### VII. Simple and Proven

Dependencies MUST be minimal, with no queue, vector database or containers. Code has no inline comments.
Each blocking rule MUST have an automated test. Bugs are fixed at their root cause. Anything untested or
failing MUST be reported plainly.

## Product Constraints

All reader-facing text is Thai. Pages are designed for mobile first. Every page and video shows the risk
disclaimer, the AI-assistance label and the data's as-of time. Staff sign in with individual accounts, and there is no
personalisation. The content API stays separate from the demo pages. Secrets live only in `.env`.

## Development Workflow

Work proceeds phase by phase and stops after each phase for the owner's review. Each phase ends with one
commit, passing tests, pages checked at phone and desktop width, and an updated `HANDOFF.md`.
`OPEN_QUESTIONS.md` records each unanswered question with the default in use.

## Governance

This constitution overrides other project documents. An amendment needs the owner's agreement, a version
change and updates to affected documents. Removing or redefining a principle is a major change, adding one
is minor, and rewording is a patch. Each phase review checks compliance, and any exception is recorded in
the plan's Complexity Tracking table.

**Version**: 3.0.0 | **Ratified**: 2026-12-22 | **Last Amended**: 2026-12-23
