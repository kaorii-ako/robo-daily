# 5 minute demo

Everything runs on this computer. Nothing is online.

## Before the demo
Do this once, in a normal terminal, because it asks for a password:
```sh
cd ~/projects/RoboWealth
RW_DATA_DIR=data/demo uv run rw user YOURNAME --role reviewer
RW_DATA_DIR=data/demo uv run rw serve --port 8001
```
Open <http://127.0.0.1:8001> and log in. The password needs 12 characters or more.

`data/demo` is a copy of the real data with **test approvals made by a script**. Your real database still shows every page as "waiting for approval". To approve the real pages yourself, run the same two commands without `RW_DATA_DIR=data/demo`. Approve the stories first, then the daily page, the weekly page and the groups. The chip group page also needs the Nvidia story approved.

To rebuild the copy later (this erases the old copy, including its login and video):
```sh
uv run rw --date 2026-12-23 demo
RW_DATA_DIR=data/demo uv run rw --date 2026-12-23 video
```

## What to click
| Minute | Open | Say |
|---|---|---|
| 0:00 | `/` สรุปวันนี้ | "One page a day about groups and funds. Every number has a source: click a small blue number." |
| 1:00 | Story 1, the chip bill. Switch รายย่อย / สถาบัน | "It has passed Congress but is not law. The page says what must happen, why we could be wrong, and how sure we are." |
| 2:00 | กลุ่ม, then เครื่องจักรผลิตชิป | "This is why the warning exists: about a third of these companies' sales come from China." |
| 2:45 | งานของผู้ตรวจ | "This is the team's page. It shows what the system read, what it threw away and why. The tariff story was refused because only one source had it." |
| 3:30 | ผลย้อนหลัง | "Each view is stored when it is published and checked later. Wrong views are shown like right ones." |
| 4:00 | `/weekly/2026-12-23`, then print preview | "One A4 page for the week, with 3 to 12 months and 1 to 3 years kept apart." |
| 4:30 | The video in `data/demo/video/2026-12-23/` | "It is made automatically from the approved page. It is a silent test." |

If a page fails, use the screenshots in `docs/review/step-6`.

## What not to claim
- Do not say it is approved by Robowealth, compliance or an analyst. All approvals are tests.
- Do not say it predicts prices. The price trend test **failed**: it did no better than a simple comparison.
- Do not say history supports the chip warning. After 9 earlier US chip rules, chip stocks did worse than world stocks over 3 months in only 33% of cases.
- Do not give an accuracy figure. No view has reached its first check date (20 January 2027).
- Do not say it is live or automatic. The 05:00 schedule is off, and a person must approve every page.
- Do not say the data is licensed. Prices and news are for demonstration only.
- Do not say it covers all important news. See `docs/review/step-3b-report.md` for what it missed.
- Do not say the AI is always right. A person corrected wording in two of the three stories today.

## Likely questions
- **What does it cost?** Nothing now. A voice for this video would be about 3,200 characters, or US$0.26 at the listed API price.
- **How long does it take?** About 5 minutes of computer time for a full run, then a person reads and approves.
- **Which AI?** Qwen3.5-9B on this computer reads the articles. Gemini's free tier writes from checked facts only. Code does all the numbers.
