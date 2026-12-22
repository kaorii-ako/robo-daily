# Data Model: Daily Thai Market Briefing

Constrained fields are listed as `Entity.field` with their rule. This file is the only place the rules are defined.

## Source
- `Source.name`: required, unique.
- `Source.licence_status`: `cleared`, `demo_only` or `unknown`; default `demo_only`.
- `Source.terms_url`: required.

Also stores a short key that matches `config/sources.yaml`.

## Snapshot
One saved collection run: edition date, start and end time, raw structured responses without article text, and a list of gaps.
- `Snapshot.edition_date`: required, Bangkok date.

## PricePoint
One daily value of a price, index or yield series: series, day, value and volume. One row per series and day.

## Article
- `Article.url`: required, unique.
- `Article.headline`: required.

Also stores source, publication time and event group. There is no body field.

## Fact
- `Fact.kind`: `observed`, `reported`, `calculated` or `hypothetical`.
- `Fact.value`: required; a decimal, a date or a short text claim of at most 300 characters.
- `Fact.source_url`: required for `observed` and `reported`; otherwise null.
- `Fact.published_at`: required for `reported`.
- `Fact.period`: required; the date or range the value describes.
- `Fact.formula`: required for `calculated` and `hypothetical`, with input fact IDs.
- `Fact.conflict_group`: nullable; shared by facts that disagree.

Also stores a key such as `ust.10y`, a label, a value type (`number`, `date` or `text`), unit, previous value, inputs and snapshot. `Fact.ref` is a number unique within the snapshot; placeholders use it. Figures inside a text claim are stored as their own facts.

## Candidate
- `Candidate.score`: 0 to 100.
- `Candidate.breakdown`: required; points for each scoring factor, including factors with no data.

## Story
- `Story.kind`: `equity_th`, `equity_us`, `fund` or `theme`.
- `Story.rank`: 1 to 5, unique within an edition.
- `Story.question`: required; the question the story answers.

## Text
One version of a story for one audience.
- `Text.audience`: `retail` or `institutional`; one text per story and audience.
- `Text.excerpt`: at most 2 sentences.
- `Text.word_count`: retail 120 to 180, institutional 300 to 500; from config. Counts model-written sections 2 to 7, not headings, tables, the view or the fund block.
- `Text.view`: written by a person only. It may be empty in draft but not at publication.
- `Fact.status`: `confirmed`, `single_source`, `conflict` or `unverified`. `Fact.moment`: `close`, `open`, `intraday`, `midday` or `afternoon`. `Fact.evidence` lists what agreed or disagreed.
- Claims from the briefing are facts of kind `briefing`. Advice and opinions are never stored as facts.

Texts and briefings also store the model that wrote them and the checks they failed.

Body blocks follow [writer-output.md](contracts/writer-output.md).

## Briefing
- `Briefing.edition_date`: required, unique.
- `Briefing.sections`: exactly 12, in order; an empty section holds a gap note.

## Episode
- `Episode.audience`: `retail` or `institutional`; one episode per edition and audience.
- `Episode.question`: required.
- `Episode.duration_s`: 600 to 1800; a shorter one is allowed with a reviewer warning.
- `Episode.video_state`: `none`, `preview`, `current` or `outdated`.

## Chapter
- `Chapter.kind`: `cold_open`, `market`, `lead`, `story`, `economy`, `risks`, `view` or `recap`.
- `Chapter.content_hash`: required; covers script, facts, scenes, theme and audio.

A story chapter links to its story. The cold open and recap list the stories they mention.

## Segment
- `Segment.number`: required, unique within an episode.
- `Segment.spoken_text`: required; contains no digits and no markup.
- `Segment.text_hash`: required.

## VoiceClip
- `VoiceClip.mode`: `mock`, `draft`, `manual` or `api`.
- `VoiceClip.cache_key`: required, unique; hash of text, voice, model and settings.
- `VoiceClip.state`: `ready`, `missing` or `outdated`.
- `VoiceClip.caption_timing`: `aligned` or `estimated`.

## Approval
- `Approval.actor`: required, not blank.
- `Approval.approved_at`: required.
- `Approval.content_hash`: required; publication is refused if it no longer matches.

## FundHolding
- `FundHolding.weight_pct`: above 0, at most 100.
- `FundHolding.as_of`: required.
- `FundHolding.source_url`: required.

## Status
Texts, briefings and episodes share `Item.status`: `draft`, `reviewed`, `approved` or `published`.

```text
draft -> reviewed -> approved -> published
any status -- edit or reject --> draft, and dependent episodes become outdated
```

Moving to approved or published requires every check to pass. Editing a published item withdraws it until it is approved again.
