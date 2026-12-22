# Writing model comparison

Ten Thai test stories (`config/test_stories.yaml`), one attempt each, no corrections. Run it with `uv run rw --date 2026-12-22 compare local` or `compare gemini`. Finished stories are kept, so a second run only fills the gaps.

| Model | Passed every automatic check | Stories with a factual or logic error, read by Claude | Speed |
|---|---|---|---|
| Qwen3.5-9B, on this computer | 1 of 10 | 7 of 10 | 53 s for all ten |
| Gemini, strong Flash model | Not run: today's free requests are spent | | |

## Errors found in the local model's stories
- 1: says a weaker baht raises the hedging cost, and gives the rate gap as 1.00%.
- 3: adds an invented 100,000 baht deposit example.
- 4: says the baht weakened by 7,349.16 dollars, and leaves out the equal-weight index it was given.
- 5: says the baht weakened by $3,635.90.
- 6: says oil caused PTTEP's rise, with no source.
- 8: calls AOT "การบินไทย", a different company.
- 9: says Alphabet rose twice as much as the Nasdaq-100, when it rose about ten times as much, and invents a resistance level.

The Thai reads fluently, but with odd phrases such as "เงินบาทอ่อนค่าขึ้น". Automatic checks caught invented numbers. They did not catch the wrong company, the baht sentences or the unsupported cause.
