# Decisions made while working alone

Started 23 December 2026. Each entry says what was unclear, what I chose and how to change it. The safer option was taken each time.

## Step 3A
1. **Goldman Sachs page.** The original page refused my request (error 403). I did not try to get round it. Press reports of the same forecast are in outlets that are not on our trusted list, so nothing was stored. To add it, open the page yourself and use the form on `/experts`, which now asks what the forecast measures.
2. **What readers see when something changes after publication.** The old rule hid a page as soon as the bill's status changed. You asked for published pages not to change, so the page now stays exactly as approved. A line above it says new information arrived and the team is checking a corrected version. A new approval is still refused while the status is wrong. There is no "take down" button. Who may remove a page, and when, is a question for the company.
3. **How a correction note is written.** Code compares the facts in the published copy with the facts now, and writes "เดิม X แก้เป็น Y" for each one that differs. If only wording or newer events changed, the note says that. The date is the approval time.
4. **Price types.** Yahoo index closes count as official closes. Yahoo futures and currency prices count as delayed, because Yahoo does not say they are settlement prices. Oil and gold now come from the InfoQuest closing report, which gives the contract month and the settlement change. The S&P 500 and Nasdaq-100 come from FRED, USD/THB from the ECB, and the 10-year yield from the US Treasury.
5. **USD/THB is the ECB rate.** 34.0954 is the THB rate divided by the USD rate, both published by the ECB on 22 December. The Bank of Thailand publishes its own rate, but its API needs a free key that you would register. InfoQuest's 34.10 and Yahoo's 34.15 agree with it within the tolerance.
6. **Two rows cannot be checked by addition.** No source reports the daily change for the 10-year yield or for USD/THB. The change is calculated from two closes of the same source, so "previous close + change = close" is always true for them. The reviewer's list says this for each row.
7. **ASML's 23%.** Marked "รายงานโดยสื่อ ยังไม่ได้ตรวจกับเอกสารของบริษัท" beside the number and in the source list. To confirm it, open page 9 of <https://www.sec.gov/Archives/edgar/data/937966/000162828026065813/a2026_10x14xpresentation.htm>, then remove `caveat` from `asml_share` in `fixtures/chip-law/event.yaml`.
8. **Expert views on reader pages.** Shown by rule: Morgan Stanley (Mike Wilson, chips and S&P 500), Merrill Chief Investment Office (Joe Quinlan) and Vanguard (Joe Davis). All four rows come from the firm's own public page. Team only: BofA Global Research (Vivek Arya), because we only have a press report, and Goldman Sachs Research, because the page could not be opened. The record says "กฎต้นแบบภายใน", never a person's name.

## Step 3B
9. **Topics.** Headlines are grouped by word rules in `config/story_topics.yaml`. The local model is asked only about headlines the rules cannot place. Letting it label every headline was slow and mostly wrong. The scores for "effect on groups" and "how wide" are starting values that I set for each topic. The investment team should review them.
10. **Two new groups.** Oil (measured by BNO) and Thai bonds (measured by ABFTH) were added, because the oil and Bank of Thailand stories had no group to point to. Neither is approved by the investment team.
11. **New free feeds.** CNBC World, Energy and Tech, NPR, Free Malaysia Today, Bangkok Post, and the Bank of Thailand's own list of decisions.
12. **Same news agency counts once.** Free Malaysia Today and Business Recorder often print AFP or Reuters. Two sites carrying the same agency count as one source.
13. **Facts are checked against the other articles.** For each statement the local model must quote the passage that supports it, and code confirms the quote is really in the article. My first version compared short summaries and accepted a claim that one article did not contain, so I replaced it.
14. **Three editions on 23 December.** The limit is 10 Gemini requests for each run. The Bank of Thailand decision came at 14:00, so it was read in a second run (`afternoon`). A third run (`evening`) tested the one-command process. Each run kept its own limit of 10. All use the free tier.
15. **Nvidia's rating cut has its own page but is not on the daily page.** Its draft was refused in two runs for the phrase "ในอีกด้านหนึ่ง", which contains a number word. I did not loosen the rule, and the third run passed. It scores 52.5 and the daily page needs 65.
16. **A test wrote to the real database.** An older test ran without its own folder and added 4 false rows to the list of model calls. I made a backup, removed the 4 rows and changed the test setup, so no test can reach the real database.
17. **Wording corrected after reading.** `rw amend` changes a phrase in a draft, runs every check again and records the change. The changes are listed in `docs/review/step-3b-report.md`.

## Step 4
18. **Past cases are chosen by a search rule.** The rule reads official rules in the US Federal Register and keeps every match, including one that loosened the limits. The rule and the list were saved before any return was calculated, and the database refuses changes after that.
19. **No summary when periods overlap.** Your rule was "fewer than 5 cases, examples only". I count only periods that do not overlap, which is stricter. The 6-month and 1-year results are therefore examples only.
20. **Past cases do not raise confidence.** They are shown to the team but add no points to the chip warning.
21. **Other major events in the same period are not marked.** I had no reliable list to check against. The page says so.
22. **One wrong price removed.** Yahoo shows 957 for the Thai bond fund on 3 April 2026, with about 1,350 on the days around it. A price that differs by more than 25% from both neighbours, while they agree with each other, is dropped and listed.
23. **The pass rule for the trend test was written into the code before the test ran.** The test failed. The trend stays team only.

## Step 5
24. **The daily run never approves.** It also cannot start twice at the same time, and a restart repeats only the steps that did not finish.
25. **Voice.** ElevenLabs documents `eleven_v4` under its Text to Dialogue API, so the request uses that address. It accepts stability, similarity and clone strength. No request has been sent, so this is untested.
26. **Extras give way before news.** The spec said to drop the lowest story when the page is too long. With three stories the page was 3,976 characters, so two stories were dropped. Now the calendar is cut to 3 items first, then the expert section moves to the group pages, and only then is a story dropped. Warnings are never shortened. The reviewer sees what was cut.
27. **The video says less than it shows.** Reading everything took 4 minutes 41 seconds. The three-line recap, closing levels and years are not read aloud, which gives 3 minutes 34 seconds. The levels stay on screen.
28. **Result dates (E601).** A result is refused if its limits were set with prices from the publication day or later, if its first price is not after publication, or if its last price is after the check date.
29. **`rw demo` was added.** It copies the database to `data/demo` and approves pages there with a throwaway account. It refuses to work inside the demo copy and never writes to the real database.
30. **The video is made from a test approval.** Real pages are still waiting for you, so the test video comes from a separate copy of the database.
31. **Bua clips are made by hand.** The owner chose this on 23 December. `rw voice --export` writes 3 texts with numbers and names spelled out in Thai. For the baht the script adds "แปลว่าเงินบาทแข็งค่าขึ้น" or "อ่อนค่าลง", from the note already in the table, because "ลดลง" alone could sound like the baht fell.
32. **The demo is public, without a login.** The owner asked for this on 23 December, replacing "login only" for the demo copy. Visitors see no approval labels. The site still says it is a test sample and not Robowealth's official site. The local app keeps its login and approval step.
33. **The voiced video is on the public site.** The owner asked for this on 23 December, after being told the free ElevenLabs plan is non-commercial. The page title, the page and every frame credit elevenlabs.io.
