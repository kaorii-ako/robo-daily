# Quickstart: Checking That It Works

These commands describe the finished build. Each phase makes its own part runnable.

## Set up

```bash
uv sync
uv run playwright install chromium
cp .env.example .env
```

ffmpeg must be installed. Live runs also need a Gemini key, an EDGAR contact email and the local reading model (`./run-reader.sh`). The offline demo needs none of them.

## Checks by phase

| Phase | Run | Expect |
|---|---|---|
| 1 | `uv run rw collect`, `rw facts`, `rw write briefing`, `rw write stories`, `rw serve` | A Thai briefing with 12 sections and a lead story in two versions. Every citation opens its source |
| 2 | `uv run rw voice export`, add clips, `rw voice build --mode manual`, `rw render` | A three-minute video. Editing one script line marks its clip outdated |
| 3 | Review and approve at `/review`, then `rw render` twice | The second render reuses every chapter. Changing one chapter remakes only that one |
| 4 | `uv run rw run` | At most five ranked stories, both editions, and a list of any failed sources |
| 5 | `make demo` with networking off | At least three stories and two episodes, with no keys |

## Tests

```bash
uv run pytest
```

Rules under test are in the [data model](data-model.md) and [writer contract](contracts/writer-output.md). Pages are checked at 390 and 1440 pixels wide.
