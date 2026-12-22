# Contract: Command Line

All commands take `--date`, default today in Bangkok. They exit with 0 on success, 1 on failure and 2 when finished with gaps or warnings.

| Command | Does |
|---|---|
| `rw brief FILE` | Read a briefing file. Exit 2 when part of it was not understood |
| `rw compare local\|gemini` | Write the 10 test stories with one model |
| `rw collect` | Fetch sources, save a snapshot, list gaps |
| `rw facts [--skip-news]` | Extract and calculate facts; `--skip-news` reuses the last reading |
| `rw select` | Score, merge and choose stories |
| `rw write briefing\|stories\|episode [--audience] [--replay]` | Generate drafts; `--replay` uses the saved AI answers and needs no key |
| `rw check` | Run every blocking rule |
| `rw voice estimate\|export\|build [--mode]` | Count characters, export text, make or match clips |
| `rw render [--chapter N] [--preview]` | Render changed chapters and join |
| `rw publish` | Publish approved items |
| `rw run [--snapshot DATE]` | Collection through to drafts and a silent preview |
| `rw serve` | Start pages and API on this machine |
| `rw schedule` | Run the morning timetable |
| `rw clips` | Make vertical clips, only when enabled |

No command approves anything. Approval happens only in the review screen.

`make demo` loads the saved demo run, including the approvals the owner gave for that run, and needs no keys.
