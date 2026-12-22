# Contract: Writer Output

The model returns JSON checked against these shapes. Text is Thai.

```text
Block     kind: fact | explainer | scenario | view | gap
          text: string with {{fact:REF}} or {{fact:REF|about}} placeholders, where REF is the fact's number in the snapshot
          fact_ids: list of IDs that support the block
Story     question, headline, excerpt, sections{2..7: [Block]}, view: [Block], table: {headers, rows of text with placeholders}
Briefing  bottom_line: [Block], market_status: [Block], sections[12]: [Block] and an optional table
Rundown   question, chapters[{kind, story_id, question, target_seconds, key_fact_ids}]
Chapter   segments[{text, scenes[{type, fact_ids, cue_text}]}], said_summary
```

## Rules

- A `fact` block needs at least one fact ID, and causes need a reported fact.
- A `scenario` names the condition that triggers it.
- An `explainer` holds general knowledge and no figures.
- The model may ask for a worked example by name; code calculates it.
- Placeholders must exist in the same snapshot.
- Digits, Thai digits and number words outside placeholders are rejected, except allowlisted names and harmless uses such as "หนึ่งใน" listed in config.
- News text claims are cited through `fact_ids` and never inserted by a placeholder.
- Words of direction such as "ปรับขึ้น" must match the sign of the figure that follows.
- A briefing part gets up to two correction rounds and a story up to three. The draft with the fewest problems is kept, and the reviewer sees what still fails.
- Words missing from the Thai dictionary are listed for the reviewer as a note. They do not block.

## Scene types

`big_number`, `line_chart`, `bars`, `breakdown_bar`, `headline_cards`, `group_cards`, `split_path`, `calendar`, `scenario_cards`, `cause_effect`, `timeline`, `region_map`
